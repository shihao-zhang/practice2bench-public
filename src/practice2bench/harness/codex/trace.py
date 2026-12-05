"""Import Codex rollout JSONL without recording the session file location."""

from __future__ import annotations

import hashlib
import json
import re
import shlex
from collections import Counter
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from pydantic import TypeAdapter

from practice2bench.episode.models import Episode, Event, Source

_EVENTS = TypeAdapter(list[Event])
_PROFILE = re.compile(
    r"""(?i)(?:\b[a-z]:[/\\]+users[/\\]+|/(?:home|Users)/)[^/\\\s"'<>]+"""
)
_METADATA = {"turn_context", "token_usage_record"}
_TELEMETRY = {
    "task_started",
    "task_complete",
    "turn_started",
    "turn_complete",
    "turn_aborted",
    "thread_settings_applied",
    "item_started",
    "item_completed",
    "token_count",
    "agent_reasoning",
    "agent_reasoning_raw_content",
    "exec_command_begin",
    "exec_command_end",
}


def _strip_locations(value: Any, aliases: list[tuple[str, str]]) -> Any:
    if isinstance(value, str):
        for location, label in aliases:
            for variant in {
                location,
                location.replace("\\", "/"),
                location.replace("\\", "\\\\"),
            }:
                if variant and variant not in ("/", "\\"):
                    value = re.sub(
                        re.escape(variant), label, value, flags=re.IGNORECASE
                    )
        return _PROFILE.sub("<home>", value)
    if isinstance(value, list):
        return [_strip_locations(item, aliases) for item in value]
    if isinstance(value, dict):
        return {
            _strip_locations(k, aliases): _strip_locations(v, aliases)
            for k, v in value.items()
        }
    return value


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(
        item["text"]
        for item in content
        if isinstance(item, dict) and isinstance(item.get("text"), str)
    )


def _relative(name: str, workspace: str, workdir: str = "") -> str | None:
    windows = bool(PureWindowsPath(workspace).drive or PureWindowsPath(name).drive)
    cls = PureWindowsPath if windows else PurePosixPath
    path = cls(name)
    base = cls(workspace)
    if workdir and not path.is_absolute():
        path = cls(workdir) / path
    if path.is_absolute():
        try:
            path = path.relative_to(base)
        except ValueError:
            return None
    if path.anchor or not path.parts or ".." in path.parts:
        return None
    return path.as_posix()


def _effects(name: str, args: Any, workspace: str) -> tuple[list[dict[str, str]], bool]:
    """Identify simple explicit file operations; flag opaque shell read sets."""
    name = name.rsplit(".", 1)[-1]
    operations: list[tuple[str, str]] = []
    workdir = ""
    if name in {"read_file", "Read", "write_file", "Write", "Edit"} and isinstance(
        args, dict
    ):
        path = args.get("path", args.get("file_path"))
        if isinstance(path, str):
            op = {"write_file": "write", "Write": "write", "Edit": "edit"}.get(
                name, "read"
            )
            operations.append((op, path))
        else:
            return [], True
    elif name == "apply_patch" and isinstance(args, str):
        for operation, file in re.findall(
            r"^\*\*\* (Add|Update|Delete) File: (.+?)\r?$", args, re.MULTILINE
        ):
            operations.append(
                (
                    {"Add": "write", "Update": "edit", "Delete": "delete"}[operation],
                    file,
                )
            )
    elif name in {"exec", "shell", "shell_command", "exec_command"}:
        if not isinstance(args, dict):
            return [], True
        cmd = args.get("cmd", args.get("command"))
        workdir = str(args.get("workdir") or "")
        if isinstance(cmd, list) and all(isinstance(s, str) for s in cmd):
            parts = cmd
        elif isinstance(cmd, str) and not any(c in cmd for c in "\r\n|;&><$()*?[]%"):
            try:
                parts = [part.strip("\"'") for part in shlex.split(cmd, posix=False)]
            except ValueError:
                return [], True
        else:
            return [], True
        if not parts or str(parts[0]).lower() not in {"cat", "get-content", "type"}:
            return [], True
        targets = parts[1:]
        if targets and targets[0].lower() in {"-literalpath", "-path", "--"}:
            targets = targets[1:]
        if not targets or any(part.startswith("-") for part in targets):
            return [], True
        operations.extend(("read", path) for path in targets)
    effects = []
    unknown = False
    for op, path in operations:
        relative = _relative(path, workspace, workdir)
        if relative is None:
            unknown = unknown or op == "read"
        else:
            effects.append({"kind": "file_effect", "op": op, "path": relative})
    return effects, unknown


def _record_events(record: dict[str, Any], workspace: str) -> list[dict[str, Any]]:
    typ = record.get("type")
    body = record.get("payload")
    if not isinstance(body, dict) or not isinstance(typ, str):
        return [{"kind": "raw", "record": record}]
    sub = body.get("type")
    if typ in _METADATA or typ == "session_meta":
        return []
    if typ == "response_item":
        if sub == "message":
            if body.get("role") in ("user", "assistant"):
                return [
                    {
                        "kind": body["role"] + "_message",
                        "text": _text(body.get("content")),
                    }
                ]
            if body.get("role") in ("system", "developer"):
                return []
        if sub in ("function_call", "custom_tool_call"):
            name = str(body.get("name", "unknown"))
            args = body.get("arguments", body.get("input"))
            if sub == "function_call" and isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    pass
            effects, unknown = _effects(name, args, workspace)
            return [
                {
                    "kind": "tool_call",
                    "name": name,
                    "call_id": body.get("call_id"),
                    "arguments": args,
                    "read_set_unknown": unknown,
                },
                *effects,
            ]
        if sub in ("function_call_output", "custom_tool_call_output"):
            return [
                {
                    "kind": "tool_result",
                    "call_id": body.get("call_id"),
                    "output": body.get("output"),
                }
            ]
        if sub == "reasoning":
            return []
    if typ == "event_msg":
        if sub in ("user_message", "agent_message") and isinstance(
            body.get("message"), str
        ):
            return [
                {
                    "kind": "user_message"
                    if sub == "user_message"
                    else "assistant_message",
                    "text": body["message"],
                    "_mirror": True,
                }
            ]
        if isinstance(sub, str) and sub in _TELEMETRY:
            return []
    return [{"kind": "raw", "record": record}]


def import_codex(path: Path) -> Episode:
    digest = hashlib.sha256()
    started: datetime | None = None
    version: str | None = None
    workspace = ""
    aliases = [(str(path.resolve()), "<session>")]
    pending: list[dict[str, Any]] = []
    canonical: Counter[tuple[str, str]] = Counter()
    with path.open("rb") as stream:
        for line_number, line in enumerate(stream, 1):
            digest.update(line)
            if not line.strip():
                continue
            try:
                record = json.loads(line.decode("utf-8-sig"))
            except ValueError:
                raise ValueError(f"invalid JSONL at line {line_number}") from None
            if not isinstance(record, dict):
                pending.append({"kind": "raw", "ts": None, "record": record})
                continue
            stamp = record.get("timestamp")
            ts = None
            if isinstance(stamp, str):
                try:
                    ts = datetime.fromisoformat(stamp)
                except ValueError:
                    pass
            if started is None:
                started = ts
            payload = record.get("payload")
            if record.get("type") == "session_meta" and isinstance(payload, dict):
                if isinstance(payload.get("cli_version"), str):
                    version = payload["cli_version"]
                if isinstance(payload.get("cwd"), str):
                    workspace = payload["cwd"]
                    aliases.append((workspace, "<workspace>"))
            for event in _record_events(record, workspace):
                if (
                    event["kind"] in ("user_message", "assistant_message")
                    and "_mirror" not in event
                ):
                    canonical[event["kind"], event["text"]] += 1
                pending.append({**event, "ts": ts})
    if not pending and started is None:
        raise ValueError("empty session or no recognizable records")
    normalized: list[dict[str, Any]] = []
    for event in pending:
        if event.pop("_mirror", False):
            identity = (event["kind"], event["text"])
            if canonical[identity]:
                canonical[identity] -= 1
                continue
        normalized.append(
            {**_strip_locations(event, aliases), "seq": len(normalized) + 1}
        )
    hexdigest = digest.hexdigest()
    return Episode(
        episode_id=f"codex-{hexdigest[:16]}",
        source=Source(agent="codex", agent_version=version, sha256=hexdigest),
        started_at=started,
        events=_EVENTS.validate_python(normalized),
    )
