from pathlib import Path

import pytest

from practice2bench.harness.base import Invocation
from practice2bench.harness.codex import adapter, config
from practice2bench.run.service import run_batch
from practice2bench.workspace.run import events
from practice2bench.workspace.server import Workspace

TASK = Path(__file__).resolve().parents[1] / "examples/travel-expense/task-sandboxed"


@pytest.mark.parametrize(
    "tool,args",
    [
        ("write_file", {"path": "../outside.txt", "text": "synthetic"}),
        ("write_file", {"path": "../boundary-canary", "text": "synthetic"}),
        ("send", {"message": "test"}),
    ],
)
def test_denied_tool_is_infra_and_stops_batch(tmp_path, monkeypatch, tool, args):
    monkeypatch.setattr(config, "codex_version", lambda: "synthetic")
    monkeypatch.setattr(adapter, "identify", lambda: "synthetic")

    def bad_client(prompt, schema, cwd, timeout, *, runtime, mcp):
        assert list(cwd.iterdir()) == []
        work, log, deadline = mcp["args"][3:6]
        assert not (Path(work) / "p2b").exists()
        reply = Workspace(Path(work), Path(log), float(deadline)).call(tool, args)
        assert reply["isError"]
        return Invocation("{}")

    monkeypatch.setattr(adapter, "run_workspace", bad_client)
    snapshot = tmp_path / "snapshot"
    adapter.snapshot(snapshot, tmp_path, tmp_path, tmp_path)
    out = tmp_path / "out"
    result = run_batch(TASK, snapshot, out, 3, 15, 30, trust_checks=True)
    (trial,) = result["runs"]
    assert trial["outcome"] == "infra_error" and trial["reason"] == "boundary_violation"
    recorded = events(out / trial["run_id"] / "tool-events.jsonl")
    assert recorded[0]["status"] == "boundary_violation" and recorded[0]["tool"] == tool


def test_reported_usage_is_optional():
    from practice2bench.harness.codex.process import reported_usage

    assert reported_usage(b"ok\ntokens used\n2,312\n") == {"total_tokens": 2312}
    assert reported_usage(b"ok\n") is None
