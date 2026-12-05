"""Antigravity CLI's native transcript_full.jsonl."""

from __future__ import annotations

import re
from collections import deque
from pathlib import Path

from practice2bench.episode.models import Episode
from practice2bench.harness.records import Records, rows


def import_trace(path: Path) -> Episode:
    trace = Records(path, "antigravity")
    pending: deque[str] = deque()
    for record in rows(trace.data):
        if not isinstance(record, dict):
            trace.raw(record)
            continue
        trace.set_meta(
            record.get("created_at"), record.get("cwd"), record.get("version")
        )
        content = record.get("content")
        typ = record.get("type")
        if typ == "USER_INPUT" and isinstance(content, str):
            pending.clear()
            match = re.search("<USER_REQUEST>(.*?)</USER_REQUEST>", content, re.DOTALL)
            trace.text("user", match.group(1).strip() if match else content)
        elif typ == "PLANNER_RESPONSE":
            pending.clear()
            if isinstance(content, str):
                trace.text("assistant", content)
            for i, call in enumerate(record.get("tool_calls") or []):
                if not isinstance(call, dict) or not isinstance(call.get("name"), str):
                    trace.raw(call)
                    continue
                call_id = f"step-{record.get('step_index', len(trace.events))}-{i}"
                trace.call(call["name"], call_id, call.get("args"))
                if call["name"] == "finish":
                    trace.structured_answer(call.get("args"))
                pending.append(call_id)
        elif typ in ("GENERIC", "ERROR", "TOOL_RESULT", "TOOL_ERROR") and pending:
            trace.result(pending.popleft(), content if content is not None else record)
        else:
            trace.raw(record)
    return trace.finish()
