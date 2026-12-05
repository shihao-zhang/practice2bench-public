import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from practice2bench import codex_process
from practice2bench.harness.codex import adapter
from practice2bench.taskpack.pack import init_pack, validate_pack
from practice2bench.verify.judge import (
    CodexJudge,
    FakeJudge,
    artifact_fingerprint,
    read_artifacts,
)
from practice2bench.verify.service import planned_judging, verify_task


def write_yaml(path, obj):
    path.write_text(yaml.safe_dump(obj), encoding="utf-8")


@pytest.fixture
def example(tmp_path):
    source, task = tmp_path / "slice", tmp_path / "task"
    for name in ("materials", "failed_output", "final_candidate"):
        (source / name).mkdir(parents=True)
    material = b"Limit 40. Only this excerpt may be sent. Omitted paragraph."
    (source / "materials/policy.md").write_bytes(material)
    (source / "materials/manifest.json").write_text(
        json.dumps(
            {
                "files": [
                    {
                        "path": "policy.md",
                        "sha256": hashlib.sha256(material).hexdigest(),
                    }
                ]
            }
        )
    )
    (source / "failed_output/bad.md").write_text("private defect")
    (source / "final_candidate/good.md").write_text("PRIVATE CANDIDATE")
    write_yaml(
        source / "slice.yaml",
        {
            "context": [
                {"kind": "user_message", "seq": 0, "text": "Review the total."}
            ],
            "test_point": "full_delivery",
            "fidelity": "full",
            "t0": 1,
            "t1": 2,
            "answerable_attested": True,
            "episode_sha256": "0" * 64,
            "created_at": "2026-10-01T00:00:00Z",
        },
    )
    init_pack(source, task, "limits", "limits")
    meta = yaml.safe_load((task / "p2b/task.yaml").read_text())
    meta["difficulty_source"] = "domain_judgment"
    write_yaml(task / "p2b/task.yaml", meta)
    base = {
        "id": "limit",
        "statement": "Enforce the limit",
        "basis": "hard_constraint",
        "source_anchor": {"file": "policy.md", "quote": "Limit 40."},
        "defect_anchor": {"file": "bad.md", "quote": "private defect"},
        "method": "judged",
        "check": None,
        "weight": 2,
        "clarifiable": False,
        "version": 1,
        "validated": False,
    }
    criteria = [
        base,
        {
            **base,
            "id": "forbidden",
            "statement": "Prohibited action performed",
            "basis": "org_convention",
            "weight": -1,
        },
    ]
    write_yaml(task / "p2b/criteria.yaml", criteria)
    validate_pack(task)
    artifacts = tmp_path / "should_fail-secret-config-B"
    artifacts.mkdir()
    (artifacts / "answer.md").write_bytes("40 元\n".encode())
    return task, artifacts


def judge_for(artifacts, limit, forbidden):
    return FakeJudge(
        {
            artifact_fingerprint(read_artifacts(artifacts)): {
                "limit": {"status": limit, "reason": "Checked the amount."},
                "forbidden": {"status": forbidden, "reason": "Checked the action."},
            }
        }
    )


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("", "empty_response"),
        ("garbled", "invalid_response"),
        ("timeout", "timeout"),
        ("rate_limited", "rate_limited"),
        ('{"status":"met"}', "invalid_response"),
    ],
)
def test_infrastructure_never_counts_as_agent_failure(example, fault, reason):
    result = verify_task(*example, FakeJudge(fault=fault))
    assert result["outcome"] == "infra_error"
    assert {error["reason"] for error in result["errors"]} == {reason}
    assert all(row["needs_human_review"] for row in result["criteria"])


def test_blind_plan_equals_sent_payload_and_omits_private_fields(example, tmp_path):
    task, artifacts = example
    judge = judge_for(artifacts, "met", "unmet")
    plan = verify_task(task, artifacts, judge, plan=True)
    assert not judge.received
    verdict = verify_task(task, artifacts, judge)
    assert verdict["data_flow_plan"] == plan
    assert plan["requests"] == [req.manifest() for req in judge.received]
    assert verdict["outcome"] == "pass"
    assert verdict["criteria"][0]["raw_response"]
    first = judge.received[0]
    pending = planned_judging(task, judge, "answer.md")
    for expected, actual in zip(pending["requests"], plan["requests"], strict=True):
        for key in ("criterion_id", "criterion_bytes", "criterion_fields", "materials"):
            assert expected[key] == actual[key]
        assert expected["artifacts"][0]["file"] == actual["artifacts"][0]["file"]
        assert expected["artifacts"][0]["bytes"] is None
    assert plan["requests"][0]["artifacts"][0]["bytes"] == len("40 元\n".encode())
    assert first.materials == {"policy.md": "Limit 40."}
    prompt = first.prompt()
    for hidden in (
        b"should_fail",
        b"secret-config-B",
        b"private defect",
        b"PRIVATE CANDIDATE",
        b"Omitted paragraph",
        b"defect_anchor",
    ):
        assert hidden not in prompt
    # The exact same response presented under a different config/sample label
    # must result in exactly the same bytes reaching the judge.
    other = tmp_path / "alt_correct-config-A"
    artifacts.rename(other)
    judge.received.clear()
    verify_task(task, other, judge)
    assert judge.received[0].prompt() == prompt


def test_hard_and_negative_failures_cannot_cancel(example):
    task, artifacts = example
    result = verify_task(task, artifacts, judge_for(artifacts, "unmet", "met"))
    assert result["outcome"] == "valid_fail"
    assert result["critical_failures"] == ["limit", "forbidden"]
    assert verify_task(task, artifacts, FakeJudge())["outcome"] == "undecidable"


def test_expired_budget_stops_before_first_judge_call(example):
    judge = FakeJudge()
    with pytest.raises(TimeoutError, match="batch_budget"):
        verify_task(*example, judge, deadline=0)
    assert not judge.received


def test_run_plan_tracks_multiple_deliverables(example):
    task, artifacts = example
    (task / "p2b/deliverables.json").write_text(
        json.dumps(["answer.md", "rows/detail.csv"])
    )
    validate_pack(task)
    (artifacts / "rows").mkdir()
    (artifacts / "rows/detail.csv").write_text("row,total\n1,40\n")
    judge = judge_for(artifacts, "met", "unmet")
    forecast = planned_judging(task, judge)
    plan = verify_task(task, artifacts, judge, plan=True)
    assert (
        [item["file"] for item in forecast["requests"][0]["artifacts"]]
        == [item["file"] for item in plan["requests"][0]["artifacts"]]
        == ["answer.md", "rows/detail.csv"]
    )


def test_deterministic_check_execution_and_plan(example):
    task, artifacts = example
    path = task / "p2b/criteria.yaml"
    criteria = yaml.safe_load(path.read_text())
    criteria[0].update(version=2, method="deterministic", check="limit.py:check")
    write_yaml(path, criteria[:1])
    check = task / "p2b/checks/limit.py"
    check.write_text(
        "def check(artifact_dir, materials_dir):\n"
        "    status = 'met' if (artifact_dir/'answer.md').read_bytes().startswith(b'40') else 'unmet'\n"
        "    return {'status': status, 'reason': (materials_dir/'policy.md').read_text()}\n"
    )
    validate_pack(task)
    assert verify_task(task, artifacts, plan=True)["requests"] == []
    assert verify_task(task, artifacts)["outcome"] == "pass"
    (artifacts / "answer.md").write_text("80")
    assert verify_task(task, artifacts)["critical_failures"] == ["limit"]
    check.write_text("raise RuntimeError('broken check')\n")
    criteria[0]["version"] = 3
    write_yaml(path, criteria[:1])
    validate_pack(task)
    assert verify_task(task, artifacts)["outcome"] == "infra_error"


def test_judge_process_receives_only_clean_home_and_explicit_input(
    example, monkeypatch, tmp_path
):
    task, artifacts = example
    real_home = tmp_path / "real-profile"
    real_home.mkdir()
    for path in ("AGENTS.md", "skills/g/SKILL.md", "config.toml", "auth.json"):
        dst = real_home / path
        dst.parent.mkdir(exist_ok=True, parents=True)
        dst.write_text("synthetic private config")
    monkeypatch.setenv("CODEX_HOME", str(real_home))
    monkeypatch.delenv("CODEX_API_KEY", raising=False)
    monkeypatch.setenv("UNRELATED_SECRET", "only-test")
    monkeypatch.setattr(codex_process, "codex_executable", lambda: "test-codex")

    def launch(cmd, *, cwd, env, input, **kwargs):
        assert list(Path(cwd).iterdir()) == []
        state = Path(env["CODEX_HOME"])
        assert sorted(p.name for p in state.iterdir()) == ["auth.json"]
        assert state != real_home
        assert (state / "auth.json").samefile(real_home / "auth.json")
        assert "UNRELATED_SECRET" not in env
        assert env["HOME"] == env["USERPROFILE"] == str(state.parent)
        assert (
            "--ignore-user-config" in cmd
            and "--ignore-rules" in cmd
            and "--no-daemon" in cmd
        )
        assert cmd[cmd.index("--sandbox") + 1] == "read-only"
        assert all(
            cmd[cmd.index(flag) - 1] == "--disable"
            for flag in (
                "apps",
                "plugins",
                "shell_tool",
                "browser_use",
                "view_image",
                "skill_search",
                "image_generation",
            )
        )
        assert cmd[cmd.index("skip_host_skill_discovery") - 1] == "--enable"
        assert "synthetic private config" not in input.decode()
        return subprocess.CompletedProcess(
            cmd, 0, b'{"status":"met","reason":"OK"}', b""
        )

    monkeypatch.setattr(codex_process.subprocess, "run", launch)
    monkeypatch.setattr(adapter, "identify", lambda: "test-1")
    result = verify_task(
        task,
        artifacts,
        CodexJudge(model="gpt-synthetic", subjects=("claude-synthetic",)),
    )
    assert result["criteria"][0]["status"] == "met"
    assert not result["errors"]


def test_links_cannot_expand_artifact_visibility(tmp_path):
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    hidden = tmp_path / "private"
    hidden.mkdir()
    (hidden / "secret.txt").write_text("private")
    if os.name == "nt":
        # Junctions exercise the real reparse-point boundary without requiring
        # developer-mode symbolic-link privileges on Windows CI workers.
        import _winapi

        try:
            _winapi.CreateJunction(str(hidden), str(artifacts / "deliverable"))
        except PermissionError:
            pytest.skip("Windows host policy restricts creation of reparse points")
    else:
        os.symlink(hidden, artifacts / "deliverable", target_is_directory=True)
    with pytest.raises(ValueError, match="linked input"):
        read_artifacts(artifacts)
