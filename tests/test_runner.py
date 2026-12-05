"""Exercise the public snapshot/run contract against a published, synthetic pack."""

import json
import subprocess
from pathlib import Path

import pytest

from practice2bench.harness.antigravity import _check_denials
from practice2bench.run.config import discover_roots, load_manifest, restore, snapshot
from practice2bench.run.service import run_batch
from practice2bench.verify.judge import FakeJudge

TASK = Path(__file__).parents[1] / "examples/travel-expense/task"


@pytest.mark.parametrize(
    ("tool", "category", "reason"),
    [
        ("run_command", "native_command", "boundary_violation"),
        ("read_file", "native_filesystem", "boundary_violation"),
        ("read_url", "native_network", "boundary_violation"),
        ("exit_plan_mode", "mode_transition", "boundary_violation"),
        ("unknown_example", "unclassified_restricted_tool", "boundary_violation"),
        ("finish", "internal_response", "internal_tool_denied"),
    ],
)
def test_run_retains_minimal_denial_evidence(setup, tmp_path, tool, category, reason):
    class DeniedRunner:
        def deliver(self, *args):
            _check_denials(
                [
                    {
                        "event": "PreToolUse",
                        "decision": "deny",
                        "tool": tool,
                        "args": {"content": "PRIVATE-BODY-MARKER"},
                    }
                ]
            )

    out = tmp_path / "rejected"
    row = run_batch(
        TASK, setup[-1], out, 1, 10, 30, agent=DeniedRunner(), trust_checks=True
    )["runs"][0]
    verdict = json.loads((out / row["run_id"] / "verdict.json").read_bytes())
    assert verdict["reason"] == reason and verdict["outcome"] == "infra_error"
    assert verdict["policy_denials"] == [{"tool": tool, "classification": category}]
    assert "PRIVATE-BODY-MARKER" not in json.dumps(verdict)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "practice2bench.run.config.codex_version", lambda: "codex-cli synthetic"
    )
    home, project, user = (tmp_path / n for n in ("codex-home", "project", "user"))
    for path in (home, project, user):
        path.mkdir()
    (project / ".git").mkdir()
    (home / "config.toml").write_text('model = "synthetic"\n')
    (home / "auth.json").write_text('{"refresh_token":"local-only"}')
    (project / "AGENTS.md").write_text("Respond in Chinese.")
    config = tmp_path / "A"
    snapshot(config, home, project, user)
    return home, project, user, config


def test_restore_does_not_replay_credentials(setup, tmp_path):
    home, project, user, config = setup
    original = load_manifest(config)
    (home / "auth.json").write_text('{"refresh_token":"rotated"}')
    (project / "AGENTS.md").write_text("A different instruction.")
    (home / "config.toml").write_text('model = "other"\n')
    b = snapshot(tmp_path / "B", home, project, user)
    assert b["config_sha256"] != original["config_sha256"]
    restore(config, discover_roots(home, project, user))
    restored = snapshot(tmp_path / "restored", home, project, user)
    assert restored["config_sha256"] == original["config_sha256"]
    assert (home / "auth.json").read_text() == '{"refresh_token":"rotated"}'
    assert all(
        b"local-only" not in p.read_bytes() for p in config.rglob("*") if p.is_file()
    )


def test_changed_reference_fails_before_any_write(setup, tmp_path):
    home, project, user, _ = setup
    config = home / "config.toml"
    config.write_text('[mcp_servers.internal.env]\nAPI_KEY="simulated-secret"\n')
    snapshot(tmp_path / "original", home, project, user)
    (project / "AGENTS.md").write_text("Later policy.")
    config.write_text('[mcp_servers.internal.env]\nAPI_KEY="replacement"\n')
    with pytest.raises(ValueError, match="Credential-bearing"):
        restore(tmp_path / "original", discover_roots(home, project, user))
    assert (project / "AGENTS.md").read_text() == "Later policy."
    assert b"simulated-secret" not in b"".join(
        p.read_bytes() for p in (tmp_path / "original").rglob("*") if p.is_file()
    )
    assert not (project / ".p2b-restore.lock").exists()


def test_plan_predictions_and_boundary(setup, tmp_path):
    config = setup[-1]
    out = tmp_path / "runs"
    plan = run_batch(TASK, config, out, 1, 10, 30, plan_only=True, fake_judge=True)
    assert plan["grading"]["implementation"] == "fake"
    assert (
        run_batch(TASK, config, out, 1, 10, 30, plan_only=True)["grading"][
            "implementation"
        ]
        == "none"
    )
    assert not out.exists()

    class CheckInput:
        def deliver(self, prompt, work, runtime, timeout):
            import hashlib

            assert hashlib.sha256(prompt).hexdigest() == plan["prompt_sha256"]
            assert {
                p.relative_to(work).as_posix() for p in work.rglob("*") if p.is_file()
            } == {f["file"] for f in plan["task_files"]}
            assert "criteria.yaml" not in prompt.decode()
            return (TASK / "p2b/samples/should_pass/review.md").read_text("utf-8")

    result = run_batch(
        TASK,
        config,
        out,
        1,
        10,
        30,
        agent=CheckInput(),
        judge=FakeJudge.for_task(TASK),
        trust_checks=True,
    )
    run = result["runs"][0]
    assert run["outcome"] == "pass"
    assert (
        json.loads((out / run["run_id"] / "meta.json").read_text("utf-8"))[
            "data_flow_plan"
        ]
        == plan
    )

    class TouchCanary:
        def deliver(self, prompt, work, runtime, timeout):
            (work.parent / "boundary-canary").write_bytes(b"changed by the test")
            return "ignored"

    stopped = run_batch(
        TASK, config, out, 3, 10, 30, agent=TouchCanary(), trust_checks=True
    )
    assert len(stopped["runs"]) == 1
    assert stopped["runs"][0]["outcome"] == "infra_error"
    assert stopped["runs"][0]["reason"] == "boundary_violation"


def test_agent_timeout_is_not_a_task_failure(setup, tmp_path):
    class Timeout:
        def deliver(self, prompt, work, runtime, timeout):
            raise subprocess.TimeoutExpired("codex", timeout)

    result = run_batch(
        TASK,
        setup[-1],
        tmp_path / "runs",
        1,
        10,
        15,
        agent=Timeout(),
        trust_checks=True,
    )
    assert result["runs"][0]["outcome"] == "timeout"


def test_mcp_only_change_has_same_effective_profile(setup, tmp_path):
    from practice2bench.report.core import build_report

    home, project, user, _ = setup
    out = tmp_path / "runs"
    snapshots = []
    plans = []

    class Recorded:
        def deliver(self, prompt, work, runtime, timeout):
            return (TASK / "p2b/samples/should_pass/review.md").read_text("utf-8")

    for enabled in ("true", "false"):
        (home / "config.toml").write_text(
            f'model = "synthetic"\n[mcp_servers.demo]\ncommand="demo"\nenabled={enabled}\n'
        )
        config = tmp_path / enabled
        snapshots.append(snapshot(config, home, project, user)["config_sha256"])
        plans.append(
            run_batch(TASK, config, out, 1, 10, 30, plan_only=True, fake_judge=True)
        )
        run_batch(
            TASK,
            config,
            out,
            2,
            10,
            90,
            agent=Recorded(),
            fake_judge=True,
            trust_checks=True,
        )
    assert snapshots[0] != snapshots[1]
    assert plans[0]["effective_config_sha256"] == plans[1]["effective_config_sha256"]
    report = build_report([out], ab=tuple(snapshots))
    pair = report["tasks"][0]["ab"]
    assert pair["conclusion"] == "inconclusive"
    assert pair["reason"] == "same_effective_configuration"
