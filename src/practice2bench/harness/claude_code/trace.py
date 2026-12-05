"""Claude Code project session JSONL."""

from pathlib import Path

from practice2bench.episode.models import Episode
from practice2bench.harness.records import Records, rows


def import_trace(path: Path) -> Episode:
    trace = Records(path, "claude-code")
    for record in rows(trace.data):
        if not isinstance(record, dict):
            trace.raw(record)
            continue
        trace.set_meta(
            record.get("timestamp"), record.get("cwd"), record.get("version")
        )
        role = record.get("type")
        message = record.get("message")
        if role not in ("user", "assistant") or not isinstance(message, dict):
            trace.raw(record)
            continue
        parts = message.get("content")
        if isinstance(parts, str):
            trace.text(role, parts)
            continue
        if not isinstance(parts, list):
            trace.raw(record)
            continue
        for part in parts:
            typ = part.get("type") if isinstance(part, dict) else None
            if typ == "text" and isinstance(part.get("text"), str):
                trace.text(role, part["text"])
            elif typ == "tool_use" and isinstance(part.get("name"), str):
                trace.call(part["name"], part.get("id"), part.get("input"))
                if part["name"] == "StructuredOutput":
                    trace.structured_answer(part.get("input"))
            elif typ == "tool_result":
                trace.result(part.get("tool_use_id"), part.get("content"))
            elif typ not in ("thinking", "redacted_thinking"):
                trace.raw(part)
    return trace.finish()
