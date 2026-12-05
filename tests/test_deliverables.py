import json
import os
import shutil
from pathlib import Path

import pytest

from practice2bench.harness.base import Invocation
from practice2bench.harness.codex import adapter
from practice2bench.run.config import snapshot
from practice2bench.run.service import CodexRunner, run_batch
from practice2bench.taskpack.deliverables import read_deliverables
from practice2bench.taskpack.pack import CRITERIA_FILE, read_criteria, validate_pack
from practice2bench.taskpack.storage import write_json, write_yaml
from practice2bench.verify.judge import FakeJudge, artifact_fingerprint

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/travel-expense/task"
NAMES = ["audit/decisions.csv", "说明.md"]
DOCUMENTS = {"audit/decisions.csv": "id,total\n1,25\n", "说明.md": "待核验。\n"}


@pytest.mark.parametrize(
    "value",
    [
        [],
        "doc.md",
        [12],
        [""],
        ["/etc/passwd"],
        ["../audit"],
        ["C:/temp/out"],
        ["foo//bar"],
        ["foo/./bar"],
        ["foo\\bar"],
        ["hi."],
        ["CON .txt"],
        ["com¹.txt"],
        ["foo/lPt3.csv"],
        ["NUL:x"],
        ["hello?.txt"],
        ["\x01file"],
        ["../x.txt"],
        ["a.md", "A.md"],
        ["r/one", "R/two"],
        ["review", "review/file"],
        ["folder/file", "folder"],
        ["é.txt", "e\u0301.txt"],
        [".hidden"],
    ],
)
def test_output_contract_rejects_unportable_names(tmp_path, value):
    write_json(tmp_path / "p2b/deliverables.json", value)
    with pytest.raises(ValueError):
        read_deliverables(tmp_path)


def test_linked_manifest_rejected(tmp_path):
    target = tmp_path / "external/deliverables.json"
    write_json(target, NAMES)
    path = tmp_path / "p2b/deliverables.json"
    path.parent.mkdir()
    try:
        path.symlink_to(target)
    except OSError:
        if os.name != "nt":
            raise
        # Windows can exercise the same path-component guard with a directory
        # junction when the account lacks the file-symlink privilege.
        import _winapi

        path.parent.rmdir()
        try:
            _winapi.CreateJunction(str(target.parent), str(path.parent))
        except PermissionError:
            pytest.skip("Windows host policy restricts creation of reparse points")
    with pytest.raises(ValueError, match="Linked"):
        read_deliverables(tmp_path)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    task = tmp_path / "task"
    shutil.copytree(EXAMPLE, task)
    assert read_deliverables(task) == ["review.md"]
    baseline = validate_pack(task)
    write_json(task / "p2b/deliverables.json", NAMES)
    with pytest.raises(ValueError, match="unfrozen"):
        validate_pack(task, persist=False)
    assert validate_pack(task)["revision_sha256"] != baseline["revision_sha256"]
    # Isolate the testing of named document delivery from travel-specific checks.
    criterion = next(c for c in read_criteria(task) if c.method == "judged")
    write_yaml(task / CRITERIA_FILE, [criterion.model_dump(mode="json")])
    validate_pack(task)
    codex_home = tmp_path / "codex"
    codex_home.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    (project / ".git").mkdir()
    monkeypatch.setattr("practice2bench.run.config.codex_version", lambda: "synthetic")
    monkeypatch.setattr(adapter, "identify", lambda: "synthetic")
    config = tmp_path / "config"
    snapshot(config, codex_home, project, tmp_path / "user")
    judge = FakeJudge(
        recordings={
            artifact_fingerprint(DOCUMENTS): {
                criterion.id: {
                    "status": "met",
                    "reason": "Checked both test documents.",
                }
            }
        }
    )
    return task, config, judge


def test_document_names_reach_model_judge_and_run_record(setup, tmp_path, monkeypatch):
    task, config, judge = setup
    out = tmp_path / "runs"
    plan = run_batch(task, config, out, 1, 10, 30, judge=judge, plan_only=True)
    assert plan["deliverables"] == NAMES
    assert {
        item["file"] for item in plan["grading"]["requests"][0]["artifacts"]
    } == set(NAMES)
    assert not out.exists()

    def model(prompt, schema, work, timeout, *, runtime):
        data = json.loads(prompt)
        assert data["deliverables"] == NAMES
        assert schema["required"] == NAMES
        assert list(schema["properties"]) == NAMES
        assert not schema["additionalProperties"]
        return Invocation(json.dumps(DOCUMENTS, ensure_ascii=False))

    monkeypatch.setattr(adapter, "run", model)
    result = run_batch(task, config, out, 1, 10, 30, judge=judge)
    record = result["runs"][0]
    assert record["outcome"] == "pass"
    run = out / record["run_id"]
    assert json.loads((run / "meta.json").read_text("utf-8"))["data_flow_plan"] == plan
    assert {
        p.relative_to(run / "artifacts").as_posix(): p.read_bytes().decode()
        for p in (run / "artifacts").rglob("*")
        if p.is_file()
    } == DOCUMENTS
    assert judge.received[0].artifacts == DOCUMENTS
    flow = json.loads((run / "verdict.json").read_text("utf-8"))["data_flow_plan"]
    assert {
        item["file"]: item["bytes"] for item in flow["requests"][0]["artifacts"]
    } == {name: len(data.encode()) for name, data in DOCUMENTS.items()}


@pytest.mark.parametrize(
    "result",
    [
        {"audit/decisions.csv": "incomplete"},
        {**DOCUMENTS, "extra.txt": "unexpected"},
        {**DOCUMENTS, "说明.md": "\x00"},
    ],
)
def test_invalid_delivery_publishes_no_partial_files(setup, tmp_path, result):
    task, config, judge = setup

    class Runner:
        def deliver(self, prompt, work, runtime, timeout):
            return result

    out = tmp_path / "runs"
    run = run_batch(task, config, out, 1, 10, 30, agent=Runner(), judge=judge)["runs"][
        0
    ]
    assert run["outcome"] == "infra_error"
    assert not list((out / run["run_id"] / "artifacts").iterdir())
    assert not judge.received


def test_duplicate_model_response_key_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(
        adapter,
        "run",
        lambda *args, **kwargs: Invocation('{"a":"value","a":"changed"}'),
    )
    with pytest.raises(ValueError, match="invalid_agent_response"):
        CodexRunner(["a"]).deliver(b"request", tmp_path, {}, 1)
