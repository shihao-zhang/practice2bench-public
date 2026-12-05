import argparse
import hashlib
import json
from pathlib import Path

import pytest

from practice2bench.episode.adapters.codex import import_codex
from practice2bench.episode.cli import register
from practice2bench.episode.models import Episode, FileEffect, Raw, ToolCall

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/travel-expense"


def call(*words: str):
    parser = argparse.ArgumentParser()
    register(parser.add_subparsers(required=True))
    args = parser.parse_args(words)
    return args.handler(args)


def test_public_session_and_cli(tmp_path):
    source = EXAMPLE / "trace/session.jsonl"
    out = tmp_path / "episode.json"
    summary = call("import", str(source), "--agent", "codex", "--out", str(out))
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    assert summary == {
        "episode_id": f"codex-{digest[:16]}",
        "events": 15,
        "messages": 9,
        "user_messages": 4,
        "tool_calls": 2,
        "file_effects": 2,
        "raw": 0,
    }
    assert call("episode", "show", str(out)) == summary
    assert b"\r\n" not in out.read_bytes()
    ep = Episode.model_validate_json(out.read_bytes())
    assert ep.source.sha256 == digest
    assert [(e.path, e.op) for e in ep.events if isinstance(e, FileEffect)] == [
        ("报销制度.md", "read"),
        ("报销明细.csv", "read"),
    ]


def test_raw_is_retained_without_location_and_mirrors_are_not_double_counted(tmp_path):
    path = tmp_path / "session.jsonl"
    root = r"C:\Users\SyntheticAuthor\work"
    action = "read_file"
    records = [
        ("session_meta", {"cwd": root, "cli_version": "0.171.0"}),
        (
            "response_item",
            {
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": "go"}],
            },
        ),
        ("event_msg", {"type": "user_message", "message": "go"}),
        ("event_msg", {"type": "agent_message", "message": "done"}),
        (
            "response_item",
            {
                "type": "function_call",
                "name": action,
                "call_id": "1",
                "arguments": json.dumps({"file_path": root + r"\docs\record.md"}),
            },
        ),
        (
            "unknown",
            {
                "type": "new",
                "nested": {"file": root + r"\docs\record.md", "flag": "retained"},
            },
        ),
    ]
    path.write_text(
        "\n".join(json.dumps({"type": t, "payload": p}) for t, p in records),
        encoding="utf-8",
    )
    ep = import_codex(path)
    assert ep.summary()["messages"] == 2
    assert ep.summary()["raw"] == 1
    assert "SyntheticAuthor" not in ep.model_dump_json()
    assert "retained" in ep.model_dump_json()
    assert isinstance(ep.events[-1], Raw)
    effect = next(e for e in ep.events if isinstance(e, FileEffect))
    assert effect.path == "docs/record.md"


def test_opaque_shell_read_is_visible(tmp_path):
    path = tmp_path / "session.jsonl"
    path.write_text(
        json.dumps(
            {
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "name": "exec_command",
                    "arguments": json.dumps({"cmd": "python audit.py"}),
                },
            }
        ),
        encoding="utf-8",
    )
    parsed = import_codex(path).events
    assert isinstance(parsed[0], ToolCall) and parsed[0].read_set_unknown


def test_bad_line_keeps_existing_output(tmp_path):
    path = tmp_path / "rollout.jsonl"
    path.write_text('{"type":"unknown"}\nnot-json', encoding="utf-8")
    out = tmp_path / "episode.json"
    out.write_text("existing", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        call("import", str(path), "--harness", "codex", "--out", str(out))
    assert out.read_text(encoding="utf-8") == "existing"


def test_published_schema_is_current():
    published = Path(__file__).resolve().parents[1] / "schemas/episode.json"
    assert json.loads(published.read_bytes()) == Episode.model_json_schema()
