"""Regression cases for model identity, diagnostics and blind audit boundaries."""

import json
import shutil
from pathlib import Path

import pytest

from practice2bench.harness import antigravity, opencode
from practice2bench.harness.base import Invocation
from practice2bench.harness.document import InvocationError
from practice2bench.harness.registry import get_harness
from practice2bench.taskpack.transcript import audit_transcript
from practice2bench.verify.judge import HarnessJudge, JudgeInput

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/travel-expense"


@pytest.mark.parametrize("name", ["antigravity", "claude-code", "opencode"])
def test_native_audit_reads_original_fields_without_disclosing_them(name, tmp_path):
    pack = tmp_path / "pack"
    shutil.copytree(EXAMPLE / "task", pack)
    candidate = (EXAMPLE / "final/review.md").read_text("utf-8")
    raw = {
        "antigravity": {
            "type": "PLANNER_RESPONSE",
            "content": "ok",
            "thinking": candidate,
        },
        "claude-code": {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "text", "text": "ok"},
                    {"type": "thinking", "thinking": candidate},
                ]
            },
        },
        "opencode": {
            "messages": [
                {
                    "type": "assistant",
                    "content": [
                        {"type": "text", "text": "ok"},
                        {"type": "reasoning", "text": candidate},
                    ],
                }
            ]
        },
    }
    source = tmp_path / "record"
    source.write_bytes(json.dumps(raw[name]).encode())
    assert "1740" not in get_harness(name).import_trace(source).model_dump_json()
    with pytest.raises(ValueError, match="candidate_contamination"):
        audit_transcript(pack, source, harness=name)
    assert candidate not in (pack / "p2b/authoring.json").read_text("utf-8")


def test_agy_links_tool_error_and_future_result_correctly(tmp_path):
    records = [
        {
            "type": "PLANNER_RESPONSE",
            "step_index": 1,
            "tool_calls": [{"name": "list_files"}, {"name": "read_file"}],
        },
        {"type": "ERROR", "content": "unavailable"},
        {"type": "GENERIC", "content": "line 1"},
        {"type": "PLANNER_RESPONSE", "tool_calls": [{"name": "missing-response"}]},
        {"type": "USER_INPUT", "content": "change topic"},
        {"type": "GENERIC", "content": "new"},
    ]
    src = tmp_path / "trace"
    src.write_bytes(b"\n".join(json.dumps(r).encode() for r in records))
    events = antigravity.adapter.import_trace(src).events
    assert [(e.call_id, e.output) for e in events if e.kind == "tool_result"] == [
        ("step-1-0", "unavailable"),
        ("step-1-1", "line 1"),
    ]
    assert events[-1].kind == "raw"


def test_unexpected_typed_output_becomes_invocation_error(tmp_path):
    for value in (b'{"event":"result","result":null}', b'{"event":"result"}'):
        with pytest.raises(InvocationError):
            antigravity._result(value, tmp_path, tmp_path / "gate")
    with pytest.raises(InvocationError):
        opencode._events(b'{"sessionID":"ses_demo","part":{"type":"text"}}', False)
    with pytest.raises(InvocationError):
        opencode._identity({"messages": [None]})


def test_finish_receipt_proves_guard_ran_but_each_tool_still_needs_its_receipt(
    tmp_path,
):
    output = b'{"event":"result","result":{"status":"SUCCESS","conversation_id":"sample","response":"ok"}}'
    path = (
        tmp_path
        / ".gemini/antigravity-cli/brain/sample/.system_generated/logs/transcript_full.jsonl"
    )
    path.parent.mkdir(parents=True)
    log = tmp_path / "receipts.jsonl"
    log.write_text('{"event":"PreToolUse","tool":"finish","decision":"allow"}')
    path.write_text(
        '{"type":"PLANNER_RESPONSE","model":"actual","tool_calls":[{"name":"finish"}]}'
    )
    assert antigravity._result(output, tmp_path, log).actual_model == "actual"
    path.write_text(
        '{"type":"PLANNER_RESPONSE","model":"actual","tool_calls":[{"name":"read_file"},{"name":"finish"}]}'
    )
    with pytest.raises(InvocationError, match="tool_policy_unverified"):
        antigravity._result(output, tmp_path, log)


def test_agy_judge_uses_role_specific_settings(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "P2B_AGY_SETTINGS",
        json.dumps({"model": "subject", "orchestrator": {"planner": "subject"}}),
    )
    monkeypatch.delenv("P2B_AGY_JUDGE_SETTINGS", raising=False)
    monkeypatch.setattr(antigravity.adapter, "executable", lambda: "agy-test")

    def observe(args, **kwargs):
        opts = json.loads(args[args.index("--settings") + 1])
        assert opts["model"] == "judge"
        assert "orchestrator" not in opts
        assert args[args.index("--model") + 1] == "judge"
        raise InvocationError("observed")

    monkeypatch.setattr(antigravity, "checked", observe)
    with pytest.raises(InvocationError, match="observed"):
        antigravity.adapter.judge_document(
            b"one", {}, tmp_path, 2, runtime={"model": "judge"}
        )


@pytest.mark.parametrize(
    ("harness", "model"),
    [
        ("claude-code", "claude-sonnet-5-5"),
        ("opencode", "local/Qwen3-4B"),
        ("antigravity", "gemini-4-carbon-high"),
    ],
)
def test_harness_judge_checks_vendor_before_invoking(harness, model, monkeypatch):
    adapter = get_harness(harness)
    calls = []

    def run(prompt, schema, work, timeout, *, runtime, **kwargs):
        assert not list(work.iterdir())
        assert b"gpt-6" not in prompt and runtime["model"] == model
        calls.append(kwargs)
        return Invocation('{"status":"met","reason":"confirmed"}', model)

    monkeypatch.setattr(adapter, "identify", lambda: "1.0.0")
    monkeypatch.setattr(adapter, "run", run)
    evidence = JudgeInput({"id": "item"}, {"review.md": "answer"}, {"sample": "source"})
    for subject, expected in (
        (model, "judge_vendor_conflict"),
        ("unpinned", "judge_vendor_unknown"),
    ):
        judge = HarnessJudge(adapter, model, (subject,))
        assert json.loads(judge.assess(evidence))["reason"] == expected
    assert not calls
    judge = HarnessJudge(adapter, model, ("gpt-6.2-astra",))
    assert json.loads(judge.assess(evidence))["status"] == "met"
    assert len(calls) == 1
    if harness == "antigravity":
        assert calls[0]["independent"]
