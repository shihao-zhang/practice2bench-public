"""Import v2 session exports and the original v1 export layout."""

import json
from pathlib import Path
from typing import Any

from practice2bench.episode.models import Episode
from practice2bench.harness.records import Records


def _map(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _message(trace: Records, record: Any) -> None:
    info = _map(_map(record).get("info")) or _map(record)
    trace.set_meta(_map(info.get("time")).get("created"))
    role = info.get("role", info.get("type"))
    if role not in ("user", "assistant"):
        trace.raw(record)
        return
    if isinstance(info.get("text"), str):
        trace.text(role, info["text"])
    parts = record.get("parts", record.get("content", []))
    if not isinstance(parts, list):
        trace.raw(parts)
        return
    for part in parts:
        typ = _map(part).get("type")
        if typ == "text" and isinstance(part.get("text"), str):
            trace.text(role, part["text"])
        elif typ in ("tool", "tool-call", "tool_call"):
            state = _map(part.get("state"))
            call_id = part.get("callID", part.get("id"))
            trace.call(
                str(part.get("tool", part.get("name", "unknown"))),
                call_id,
                state.get("input", part.get("input")),
            )
            output = state.get(
                "content", state.get("output", state.get("error", part.get("output")))
            )
            if output is not None:
                trace.result(call_id, output)
        elif typ not in ("reasoning", "step-start", "step-finish"):
            trace.raw(part)
    for file in info.get("files") or ():
        trace.raw(file)


def import_trace(path: Path) -> Episode:
    trace = Records(path, "opencode")
    try:
        export = json.loads(trace.data)
    except ValueError:
        raise ValueError("Expected OpenCode session export JSON") from None
    if not isinstance(export, dict) or not isinstance(export.get("messages"), list):
        raise ValueError("Missing OpenCode export messages")  # noqa: TRY004
    meta = _map(export.get("info"))
    trace.set_meta(
        _map(meta.get("time")).get("created"),
        meta.get("directory", _map(meta.get("location")).get("directory")),
        meta.get("version"),
    )
    for record in export["messages"]:
        _message(trace, record)
    return trace.finish()
