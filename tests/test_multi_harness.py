"""Synthetic interoperability tests, with no model or executable required."""

import json
import shutil
from pathlib import Path

import pytest

from practice2bench.harness import antigravity, claude_code, opencode
from practice2bench.harness.antigravity.gate import decision
from practice2bench.harness.document import InvocationError, local_endpoint
from practice2bench.harness.registry import get_harness
from practice2bench.harness.snapshot import load_manifest
from practice2bench.slicing.core import freeze
from practice2bench.taskpack.transcript import audit_transcript

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/travel-expense"
FILES = {
    "claude-code": "session.jsonl",
    "antigravity": "transcript_full.jsonl",
    "opencode": "session.json",
}


@pytest.mark.parametrize("name", FILES)
def test_trace_roundtrip(name, tmp_path):
    adapter = get_harness(name)
    src = EXAMPLE / "trace" / name / FILES[name]
    raw = {"future_record": True, "type": "future"}
    path = tmp_path / "trace"
    if src.suffix == ".json":
        obj = json.loads(src.read_bytes())
        obj["messages"].append(raw)
        path.write_text(json.dumps(obj), encoding="utf-8")
    else:
        path.write_bytes(src.read_bytes() + b"\n" + json.dumps(raw).encode() + b"\n")
    episode = adapter.import_trace(path)
    assert episode.source.agent == name
    counts = episode.summary()
    assert counts["user_messages"] == 4 and counts["messages"] == 9
    assert counts["tool_calls"] == 2 and counts["file_effects"] == 2
    assert episode.events[-1].kind == "raw" and episode.events[-1].record == raw
    assert [e.path for e in episode.events if e.kind == "file_effect"] == [
        "报销制度.md",
        "报销明细.csv",
    ]
    ep = tmp_path / "ep.json"
    ep.write_bytes(episode.model_dump_json().encode())
    summary = freeze(
        ep,
        8,
        9,
        [EXAMPLE / "materials"],
        [EXAMPLE / "final"],
        "full_delivery",
        tmp_path / "slice",
    )
    assert summary["fidelity"] == "full" and not summary["answerable_attested"]


@pytest.mark.parametrize(
    ("name", "instruction", "setting", "folder"),
    [
        ("claude-code", "CLAUDE.md", "settings.json", ".claude/skills"),
        ("opencode", "AGENTS.md", "opencode.json", ".opencode/skills"),
        ("antigravity", "GEMINI.md", "antigravity-cli/settings.json", ".agents/skills"),
    ],
)
def test_snapshot_restore_and_no_credential_copy(
    name, instruction, setting, folder, tmp_path, monkeypatch
):
    adapter = get_harness(name)
    monkeypatch.setattr(adapter, "identify", lambda: "test 1.0.0")
    monkeypatch.delenv("P2B_AGY_SETTINGS", raising=False)
    home = tmp_path / "profile"
    project = tmp_path / "project"
    user = tmp_path / "person"
    (project / ".git").mkdir(parents=True)
    user.mkdir()
    (home / setting).parent.mkdir(parents=True)
    (home / setting).write_text('{"model":"test-v1"}')
    (project / instruction).write_text("Use the initial policy.")
    (home / "auth.json").write_text("AUTH_PLACEHOLDER")
    skill = project / folder / "audit"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("Help an expert review a sample.")
    (skill / "worker.py").write_text("print(1)")
    (skill / ".env").write_text("AUTH_PLACEHOLDER")
    before = tmp_path / "A"
    adapter.snapshot(before, home, project, user)
    manifest = load_manifest(before)
    assert manifest["runtime"]["model"] == "test-v1"
    assert sorted(x["path"] for x in adapter.instruction_files(manifest)) == sorted(
        [instruction, f"{folder}/audit/SKILL.md"]
    )
    assert any(x["path"].endswith("worker.py") for x in manifest["files"])
    assert not any(
        b"AUTH_PLACEHOLDER" in p.read_bytes() for p in before.rglob("*") if p.is_file()
    )
    (project / instruction).write_text("Modified policy.")
    (home / setting).write_text('{"model":"test-v2"}')
    (skill / "worker.py").unlink()
    (home / "auth.json").write_text("UPDATED")
    changed = adapter.snapshot(tmp_path / "B", home, project, user)
    assert changed["config_sha256"] != manifest["config_sha256"]
    adapter.restore(before, home, project, user)
    result = adapter.snapshot(tmp_path / "again-A", home, project, user)
    assert result["config_sha256"] == manifest["config_sha256"]
    assert (home / "auth.json").read_text() == "UPDATED"


def test_claude_restricts_tools_and_emits_reported_model(tmp_path, monkeypatch):
    a = claude_code.adapter
    monkeypatch.setattr(a, "executable", lambda: "test-cli")

    def reply(args, **kwargs):
        assert args[args.index("--tools") + 1] == ""
        assert "--strict-mcp-config" in args and "--safe-mode" in args
        assert kwargs["data"] == b"one"
        return b'{"is_error":false,"subtype":"success","structured_output":{"document":"ok"},"modelUsage":{"actual":{}}}'

    monkeypatch.setattr(claude_code, "checked", reply)
    answer = a.run(b"one", {}, tmp_path, 5, runtime={"model": "requested"})
    assert answer.actual_model == "actual" and json.loads(answer.text) == {
        "document": "ok"
    }


def test_opencode_applies_deny_and_reads_export(tmp_path, monkeypatch):
    a = opencode.adapter
    monkeypatch.setattr(a, "executable", lambda: "test-cli")

    def reply(args, **kwargs):
        assert "--standalone" in args
        cfg = json.loads((kwargs["cwd"] / "opencode.json").read_text())
        assert cfg["agents"]["p2b"]["permissions"] == [
            {"action": "*", "resource": "*", "effect": "deny"}
        ]
        if "export" in args:
            assert "ses_demo" in args
            return b'{"info":{"id":"ses_demo","tokens":{"count":12}},"messages":[{"type":"assistant","model":{"id":"actual"}}]}'
        return b'{"sessionID":"ses_demo","part":{"type":"text","text":"ok"}}'

    monkeypatch.setattr(opencode, "checked", reply)
    answer = a.run(b"one", {}, tmp_path, 5, runtime={"model": "provider/model"})
    assert (answer.text, answer.actual_model, answer.usage) == (
        "ok",
        "actual",
        {"count": 12},
    )
    with pytest.raises(InvocationError, match="tool_policy_violation"):
        opencode._events(b'{"sessionID":"ses_demo","part":{"type":"tool"}}', False)


def test_agy_goes_through_hook_and_checks_native_evidence(tmp_path):
    out = b'{"event":"result","result":{"status":"SUCCESS","conversation_id":"demo","response":"ok"}}'
    path = (
        tmp_path
        / ".gemini/antigravity-cli/brain/demo/.system_generated/logs/transcript_full.jsonl"
    )
    path.parent.mkdir(parents=True)
    path.write_text(
        '{"type":"PLANNER_RESPONSE","model":"actual","tool_calls":[{"name":"read_file"}]}'
    )
    log = tmp_path / "hook.jsonl"
    log.write_text('{"event":"PreInvocation"}\n')
    with pytest.raises(InvocationError, match="tool_policy_unverified"):
        antigravity._result(out, tmp_path, log)
    event = decision({"hookEventName": "PreToolUse", "toolCall": {"name": "read_file"}})
    assert event["decision"] == "deny"
    with log.open("a") as f:
        f.write(json.dumps({**event, "tool": "read_file"}))
    assert antigravity._result(out, tmp_path, log).actual_model == "actual"
    assert (
        decision({"hookEventName": "PreToolUse", "toolCall": {"name": "finish"}})[
            "decision"
        ]
        == "allow"
    )


@pytest.mark.parametrize(
    "value",
    [
        "https://example.invalid",
        "http://a@127.0.0.1",
        "http://127.0.0.1?q=token",
        "http://127.0.0.1/other",
    ],
)
def test_local_model_address_requires_plain_loopback(value):
    with pytest.raises(ValueError):
        local_endpoint(value)


@pytest.mark.parametrize("name", FILES)
def test_native_blind_transcript_audit(name, tmp_path):
    pack = tmp_path / "task"
    shutil.copytree(EXAMPLE / "task", pack)
    reply = (EXAMPLE / "final/review.md").read_text("utf-8")

    def record(text):
        if name == "claude-code":
            return {"type": "user", "message": {"content": text}}
        if name == "antigravity":
            return {
                "type": "USER_INPUT",
                "content": f"<USER_REQUEST>{text}</USER_REQUEST>",
            }
        return {"messages": [{"type": "user", "text": text}]}

    source = tmp_path / FILES[name]
    source.write_bytes(
        json.dumps(record("Review using the information available")).encode()
    )
    assert audit_transcript(pack, source, harness=name)["status"] == "clean"
    source.write_bytes(json.dumps(record(reply)).encode())
    with pytest.raises(ValueError, match="candidate_contamination"):
        audit_transcript(pack, source, harness=name)
