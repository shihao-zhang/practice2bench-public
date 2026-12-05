"""Exercise the public combination workflow with synthetic harness responses."""

import json
import shutil
from pathlib import Path

import pytest

from practice2bench.cli import dispatch, main
from practice2bench.harness.base import Invocation
from practice2bench.harness.codex import adapter, config
from practice2bench.harness.combo import Combo, TrialIdentity
from practice2bench.harness.registry import adapters
from practice2bench.harness.snapshot import save_snapshot
from practice2bench.harness.vendors import model_vendor, vendor_gate
from practice2bench.taskpack.pack import validate_pack
from practice2bench.taskpack.storage import load_yaml, write_yaml
from practice2bench.verify.judge import HarnessJudge
from practice2bench.verify.service import verify_task

ROOT = Path(__file__).parents[1]
EX = ROOT / "examples/travel-expense"


def cli(*args):
    return dispatch([str(a) for a in args], as_json=True)


@pytest.fixture
def profile(tmp_path, monkeypatch):
    root = tmp_path / "profile"
    root.mkdir()
    (root / "AGENTS.md").write_text("SUT_PRIVATE_INSTRUCTION", encoding="utf-8")
    flags = ["--home", root, "--project", root, "--user-root", root]
    monkeypatch.setattr(config, "codex_version", lambda: "test.1")
    monkeypatch.setattr(adapter, "identify", lambda: "test.1")
    snapshot = tmp_path / "snapshot"
    cli("snapshot", "--harness", "codex", "--out", snapshot, *flags)
    return snapshot, flags


@pytest.fixture
def task(tmp_path):
    # Use one local criterion and one judged criterion to exercise both
    # channels with a minimal number of subprocesses.
    task = tmp_path / "task"
    shutil.copytree(EX / "task", task)
    path = task / "p2b/criteria.yaml"
    items = load_yaml(path)
    criteria = [
        next(c for c in items if c["method"] == method)
        for method in ("deterministic", "judged")
    ]
    write_yaml(path, criteria)
    validate_pack(task)
    return task


def combo(profile, model=None):
    snapshot, _ = profile
    out = snapshot.parent / ((model or "unknown") + ".yaml")
    flags = ["--model", model] if model else []
    data = cli(
        "combo",
        "create",
        "--harness",
        "codex",
        "--snapshot",
        snapshot,
        "--out",
        out,
        *flags,
    )
    assert data["snapshot"] == "snapshot"
    assert data["model"] == (model or "unpinned")
    return out


def stub(monkeypatch, task, *, actuals=None):
    document = (task / "p2b/samples/should_pass/review.md").read_text("utf-8")
    calls = []

    def run(prompt, schema, work, timeout, *, runtime):
        model = runtime.get("model")
        actual = (actuals or {}).get(model, model)
        data = json.loads(prompt)
        if "criterion" in data:
            calls.append(("judge", model))
            assert list(work.iterdir()) == []
            assert "SUT_PRIVATE_INSTRUCTION" not in prompt.decode()
            assert not {"requested_model", "combo_sha256", "snapshot"} & data.keys()
            return Invocation(
                json.dumps({"status": "met", "reason": "Within policy."}), actual
            )
        assert "SUT_PRIVATE_INSTRUCTION" in prompt.decode()
        assert not {"criteria", "critical_failures", "final_candidate"} & data.keys()
        calls.append(("subject", model))
        return Invocation(
            json.dumps({"document": document}), actual, {"synthetic": True}
        )

    monkeypatch.setattr(adapter, "run", run)
    return calls


def test_current_schemas():
    for name, model in [("combo", Combo), ("trial-identity", TrialIdentity)]:
        assert (
            json.loads((ROOT / "schemas" / (name + ".json")).read_bytes())
            == model.model_json_schema()
        )


def test_registry_capabilities_and_aliases(profile, tmp_path, capsys, monkeypatch):
    listing = cli("harness", "list")["harnesses"]
    row = next(r for r in listing if r["name"] == "codex")
    assert row["installed"] and row["version"] == "test.1"
    assert row["capabilities"]["import_trace"] and row["capabilities"]["run"]
    trace = EX / "trace/session.jsonl"
    new = cli("import", trace, "--harness", "codex", "--out", tmp_path / "one")
    old = cli("import", trace, "--agent", "codex", "--out", tmp_path / "two")
    assert new == old and "--agent" in capsys.readouterr().err
    snapshot, flags = profile
    assert cli("config", "snapshot", "--out", tmp_path / "tmp", *flags)["files"]
    assert "Deprecated config snapshot" in capsys.readouterr().err
    assert cli("config", "restore", snapshot, *flags)["restored"] == 0
    assert "Deprecated config restore" in capsys.readouterr().err
    plan = cli("run", EX / "task", "--config", snapshot, "--plan")
    assert plan["grading"]["requests"] == [] and "--config" in capsys.readouterr().err
    monkeypatch.setitem(adapters(), "empty", type("Empty", (), {"name": "empty"})())
    with pytest.raises(ValueError, match="cannot import"):
        cli("import", trace, "--harness", "empty", "--out", tmp_path / "invalid")
    assert not (tmp_path / "invalid").exists()


def test_vendor_mapping_is_by_model_and_user_extensions_are_exact(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.delenv("P2B_HOME", raising=False)
    path = tmp_path / ".p2b/vendors.yaml"
    path.parent.mkdir()
    path.write_text("private/router-1: Google\ngpt-test: pretend\nunpinned: pretend\n")
    assert model_vendor("gateway/anthropic/claude-4") == "anthropic"
    assert model_vendor("openrouter/google/gemini-4:free") == "google"
    assert model_vendor("Orchestrator (Carbon)") == "google"
    assert model_vendor("PRIVATE/ROUTER-1") == "google"
    assert model_vendor("private/router-2") is None
    assert model_vendor("unpinned") is None
    assert model_vendor("gpt-test") == "openai"
    assert (
        vendor_gate("gemini-4", ["gpt-test", "private/router-1"])
        == "judge_vendor_conflict"
    )


@pytest.mark.parametrize(
    ("model", "judge", "reason"),
    [
        ("gpt-test", "gpt-judge", "judge_vendor_conflict"),
        (None, "gemini-test", "judge_vendor_unknown"),
        ("claude-test", "unknown-model", "judge_vendor_unknown"),
        ("claude-test", "gpt-judge", None),
    ],
)
def test_verify_vendor_gate_before_send(
    profile, task, model, judge, reason, monkeypatch
):
    subject = combo(profile, model)
    calls = stub(monkeypatch, task)
    args = [
        "verify",
        task,
        "--trust-checks",
        task / "p2b/samples/should_pass",
        "--combo",
        subject,
        "--judge",
        "codex:" + judge,
    ]
    plan = cli(*args, "--plan")
    assert not calls
    verdict = cli(*args)
    assert verdict["data_flow_plan"] == plan
    assert verdict["criteria"][0]["status"] == "met"
    if reason:
        assert not calls and not plan["requests"]
        assert plan["blocked_reason"] == verdict["criteria"][1]["reason"] == reason
        assert verdict["criteria"][1]["status"] == "undecidable"
        assert verdict["outcome"] == "undecidable"
    else:
        assert calls == [("judge", judge)]
        assert plan["model_vendor"] == "openai" and plan["harness_version"] == "test.1"
        assert verdict["outcome"] == "pass"


def test_standalone_missing_provenance_sends_nothing(task):
    plan = cli(
        "verify",
        task,
        "--trust-checks",
        task / "p2b/samples/should_pass",
        "--judge",
        "codex:gpt-test",
        "--plan",
    )
    assert plan["blocked_reason"] == "judge_vendor_unknown" and not plan["requests"]


def test_independent_judge_snapshot_controls_runtime_and_receiving_service(
    profile, task, tmp_path, monkeypatch
):
    subject = combo(profile, "claude-test")
    judge_snapshot = tmp_path / "judge-profile"
    endpoint = "http://localhost:17273"
    save_snapshot(
        judge_snapshot,
        {},
        lambda roots, objects: ([], {"local_endpoint": endpoint, "model": "old"}),
        harness="codex",
        version="test.1",
        credentials=[],
    )
    monkeypatch.setattr(
        adapter,
        "provider_for",
        lambda runtime: runtime["local_endpoint"],
        raising=False,
    )
    invokes = []

    def run(prompt, schema, work, timeout, *, runtime):
        assert (
            list(work.iterdir()) == []
            and "SUT_PRIVATE_INSTRUCTION" not in prompt.decode()
        )
        invokes.append(runtime)
        return Invocation(
            '{"status":"met","reason":"Within policy."}', runtime["model"]
        )

    monkeypatch.setattr(adapter, "run", run)
    args = [
        "verify",
        task,
        task / "p2b/samples/should_pass",
        "--combo",
        subject,
        "--judge",
        "codex:gpt-test",
        "--judge-snapshot",
        judge_snapshot,
        "--trust-checks",
    ]
    plan = cli(*args, "--plan")
    assert plan["service"] == endpoint and not invokes
    result = cli(*args)
    assert result["data_flow_plan"] == plan
    assert invokes == [{"local_endpoint": endpoint, "model": "gpt-test"}]


def test_interleave_records_actual_models_and_pairwise_comparisons(
    profile, task, tmp_path, monkeypatch
):
    models = ["gpt-test", "claude-test", "gemini-test"]
    args = ["run", task, "--trust-checks"]
    ids = []
    for model in models:
        path = combo(profile, model)
        ids.append(Combo.load(path).id)
        args += ["--combo", path]
    runs = tmp_path / "runs"
    args += [
        "--runs",
        "2",
        "--judge",
        "codex:deepseek-test",
        "--interleave",
        "--out",
        runs,
    ]
    calls = stub(monkeypatch, task)
    plan = cli(*args, "--plan")
    assert not calls and plan["order"] == ids * 2
    batch = cli(*args)
    assert batch["requested_runs"] == 6
    assert (
        calls == [("subject", m) for m in models] * 2 + [("judge", "deepseek-test")] * 6
    )
    for seq, row in enumerate(batch["runs"]):
        meta = json.loads((runs / row["run_id"] / "meta.json").read_bytes())
        identity = TrialIdentity.model_validate(meta)
        assert (identity.sequence, identity.phase, identity.trial) == (
            seq + 1,
            "ab",
            seq // 3 + 1,
        )
        assert identity.requested_model == identity.actual_model == models[seq % 3]
        assert row["outcome"] == "pass"
        assert identity.snapshot_manifest["config_sha256"] == identity.snapshot_sha256
        assert meta["data_flow_plan"] == plan["combos"][seq % 3]
    report = cli("report", runs, "--ab", *ids)
    assert report["alerts"][0]["reason"] == "multiple_comparisons"
    pairs = report["tasks"][0]["comparisons"]
    assert [(c["config_a"], c["config_b"]) for c in pairs] == [
        (ids[0], ids[1]),
        (ids[0], ids[2]),
        (ids[1], ids[2]),
    ]
    assert all(c["a"]["runs"] == 2 and c["conclusion"] == "inconclusive" for c in pairs)
    assert pairs[0]["changes"]["fields"]["requested_model"] == {
        "a": models[0],
        "b": models[1],
    }


def test_later_actual_subject_constrains_entire_batch(
    profile, task, tmp_path, monkeypatch
):
    a = combo(profile, "gpt-test")
    b = combo(profile, "claude-test")
    calls = stub(monkeypatch, task, actuals={"claude-test": "gemini-reported"})
    out = tmp_path / "out"
    result = cli(
        "run",
        task,
        "--trust-checks",
        "--combo",
        a,
        "--combo",
        b,
        "--interleave",
        "--judge",
        "codex:gemini-test",
        "--out",
        out,
    )
    assert calls == [("subject", "gpt-test"), ("subject", "claude-test")]
    assert all(row["outcome"] == "undecidable" for row in result["runs"])
    report = cli("report", out)
    alert = report["alerts"][0]
    assert alert["reason"] == "judge_vendor_conflict" and len(alert["runs"]) == 2
    assert "different model vendor" in alert["action"]


def test_changed_judge_vendor_retracts_earlier_decisions(
    profile, task, tmp_path, monkeypatch
):
    path = combo(profile, "gpt-test")
    stub(monkeypatch, task)
    invoke = adapter.run
    actual = iter(("claude-original", "gpt-unexpected"))

    def redirected(*args, **kwargs):
        result = invoke(*args, **kwargs)
        if "criterion" in json.loads(args[0]):
            return Invocation(result.text, next(actual))
        return result

    monkeypatch.setattr(adapter, "run", redirected)
    out = tmp_path / "runs"
    batch = cli(
        "run",
        task,
        "--trust-checks",
        "--combo",
        path,
        "--judge",
        "codex:claude-requested",
        "--runs",
        "2",
        "--out",
        out,
    )
    assert all(row["outcome"] == "undecidable" for row in batch["runs"])
    for row in batch["runs"]:
        verdict = json.loads((out / row["run_id"] / "verdict.json").read_bytes())
        assert verdict["criteria"][1]["reason"] == "judge_vendor_conflict"
        assert len(verdict["data_flow_plan"]["requests"]) == 1
        assert verdict["judge_faults"][0]["reason"] == "judge_vendor_conflict"


def test_versions_checked_before_first_judge_and_sut(
    profile, task, tmp_path, monkeypatch
):
    subject = combo(profile, "gpt-test")
    judge = HarnessJudge(
        adapter, "claude-test", ("gpt-test",), expected_version="test.1"
    )
    monkeypatch.setattr(adapter, "identify", lambda: "test.2")
    with pytest.raises(ValueError, match="version changed"):
        cli(
            "run",
            task,
            "--trust-checks",
            "--combo",
            subject,
            "--out",
            tmp_path / "never",
        )
    with pytest.raises(ValueError, match="version changed"):
        verify_task(task, task / "p2b/samples/should_pass", judge, trust_checks=True)
    with pytest.raises(ValueError, match="version changed"):
        cli(
            "verify",
            task,
            "--trust-checks",
            task / "p2b/samples/should_pass",
            "--combo",
            subject,
            "--judge",
            "codex:claude-test",
            "--judge-snapshot",
            profile[0],
        )


@pytest.mark.parametrize("sample", ["should_pass", "should_fail"])
def test_cli_rejects_stale_versions_from_combo_and_adjacent_metadata(
    profile, task, tmp_path, monkeypatch, capsys, sample
):
    path = combo(profile, "claude-test")
    monkeypatch.setattr(adapter, "identify", lambda: "test.2")
    calls = stub(monkeypatch, task)
    artifacts = tmp_path / "artifacts"
    shutil.copytree(task / "p2b/samples" / sample, artifacts)
    options = [
        "verify",
        str(task),
        str(artifacts),
        "--trust-checks",
        "--judge",
        "codex:gpt-judge",
    ]
    assert main([*options, "--combo", str(path)]) == 2
    assert json.loads(capsys.readouterr().err)["kind"] == "harness_version_mismatch"
    (tmp_path / "meta.json").write_text(
        json.dumps(
            {
                "harness": "codex",
                "harness_version": "test.1",
                "requested_model": "claude-test",
            }
        )
    )
    assert main(options) == 2
    assert json.loads(capsys.readouterr().err)["kind"] == "harness_version_mismatch"
    assert not calls


def test_plan_does_not_probe_an_unavailable_judge(task, tmp_path, monkeypatch):
    def fail():
        pytest.fail("a plan queried an executable")

    monkeypatch.setattr(adapter, "identify", fail)
    path = tmp_path / "artifacts"
    shutil.copytree(task / "p2b/samples/should_pass", path)
    (tmp_path / "meta.json").write_text(json.dumps({"requested_model": "claude-test"}))
    plan = cli("verify", task, path, "--judge", "codex:gpt-judge", "--plan")
    assert plan["requests"] and plan["harness_version"] is None


def test_mid_batch_judge_version_failure_keeps_deterministic_failure(
    profile, task, tmp_path, monkeypatch
):
    path = combo(profile, "claude-test")

    def change_version(prompt, *args, **kwargs):
        assert "materials" in json.loads(prompt)
        monkeypatch.setattr(adapter, "identify", lambda: "test.2")
        document = (task / "p2b/samples/should_fail/review.md").read_text("utf8")
        return Invocation(json.dumps({"document": document}), "claude-test")

    monkeypatch.setattr(adapter, "run", change_version)
    out = tmp_path / "batch"
    batch = cli(
        "run",
        task,
        "--combo",
        path,
        "--out",
        out,
        "--judge",
        "codex:gpt-judge",
        "--trust-checks",
    )
    result = json.loads(
        (out / batch["runs"][0]["run_id"] / "verdict.json").read_bytes()
    )
    assert result["outcome"] == "valid_fail"
    assert result["critical_failures"] == ["total"]
    assert result["data_flow_plan"]["requests"] == []
    assert result["judge_faults"] == [
        {"id": "invoice", "reason": "harness_version_mismatch"}
    ]


def test_unpinned_policy_and_reported_vendor_are_distinct(
    profile, task, tmp_path, monkeypatch
):
    path = combo(profile)
    calls = stub(monkeypatch, task, actuals={None: "gpt-actual"})
    out = tmp_path / "batch"
    args = [
        "run",
        task,
        "--combo",
        path,
        "--out",
        out,
        "--judge",
        "codex:gpt-judge",
        "--trust-checks",
    ]
    plan = cli(*args, "--plan")
    batch = cli(*args)
    folder = out / batch["runs"][0]["run_id"]
    meta = json.loads((folder / "meta.json").read_bytes())
    result = json.loads((folder / "verdict.json").read_bytes())
    assert meta["actual_model"] == "gpt-actual" and meta["model_vendor"] == "openai"
    assert meta["requested_model"] == "unpinned" and meta["requested_vendor"] is None
    assert calls == [("subject", None)]
    assert result["data_flow_plan"]["requests"] == []
    assert (
        plan["grading"]["blocked_reason"]
        == result["criteria"][1]["reason"]
        == "judge_vendor_unknown"
    )


@pytest.mark.parametrize(
    "arguments",
    [
        ["import", str(EX / "trace/session.jsonl")],
        ["snapshot"],
        ["demo", "--example", str(EX)],
    ],
)
def test_new_entry_points_require_explicit_harness(arguments, tmp_path, capsys):
    out = tmp_path / "never"
    assert main([*arguments, "--out", str(out)]) == 2
    assert json.loads(capsys.readouterr().err)["kind"] == "harness_required"
    assert not out.exists()
