"""Build Episodes from native message and tool records."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from practice2bench.episode.models import Episode

_HOME = re.compile(r"""(?i)(?:[a-z]:[/\\]+users[/\\]+|/(?:home|Users)/)[^/\\\s'"<>]+""")


def rows(data: bytes) -> Iterator[Any]:
    for line_no, line in enumerate(data.splitlines(), 1):
        if line.strip():
            try:
                yield json.loads(line)
            except ValueError:
                raise ValueError(f"Invalid trace JSONL at line {line_no}") from None


def timestamp(raw: Any) -> datetime | None:
    try:
        if isinstance(raw, (int, float)):
            return datetime.fromtimestamp(raw / 1000, tz=UTC)
        if isinstance(raw, str):
            return datetime.fromisoformat(raw)
    except (ValueError, OverflowError, OSError):
        pass
    return None


def decode_arguments(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


class Records:
    def __init__(self, path: Path, name: str):
        self.name = name
        self.path = str(path.resolve())
        self.data = path.read_bytes()
        self.workspace = ""
        self.version: str | None = None
        self.events: list[dict[str, Any]] = []
        self.ts: datetime | None = None
        self.started: datetime | None = None

    def _clean(self, value: Any) -> Any:
        if isinstance(value, str):
            for location, replacement in (
                (self.path, "<trace>"),
                (self.workspace, "<workspace>"),
            ):
                if len(location) > 1:
                    for pattern in (
                        location,
                        location.replace("\\", "/"),
                        location.replace("\\", "\\\\"),
                    ):
                        value = re.sub(
                            re.escape(pattern), replacement, value, flags=re.IGNORECASE
                        )
            return _HOME.sub("<home>", value)
        if isinstance(value, list):
            return [self._clean(v) for v in value]
        if isinstance(value, dict):
            return {self._clean(k): self._clean(v) for k, v in value.items()}
        return value

    def set_meta(self, stamp: Any, directory: Any = None, version: Any = None) -> None:
        self.ts = timestamp(stamp)
        if self.started is None:
            self.started = self.ts
        if isinstance(directory, str) and directory:
            self.workspace = directory
        if isinstance(version, str):
            self.version = version

    def add(self, kind: str, **fields: Any) -> None:
        self.events.append(
            {
                "seq": len(self.events) + 1,
                "ts": self.ts,
                "kind": kind,
                **self._clean(fields),
            }
        )

    def text(self, role: str, text: str) -> None:
        if text:
            self.add(role + "_message", text=text)

    def structured_answer(self, payload: Any) -> None:
        value = decode_arguments(payload)
        if isinstance(value, dict) and isinstance(value.get("document"), str):
            text = value["document"]
        else:
            text = json.dumps(value, ensure_ascii=False)
        self.text("assistant", text)

    def call(self, name: str, call_id: Any, arguments: Any) -> None:
        args = decode_arguments(arguments)
        op = {
            "read": "read",
            "readfile": "read",
            "viewfile": "read",
            "write": "write",
            "writetofile": "write",
            "writefile": "write",
            "edit": "edit",
            "editfile": "edit",
            "multiedit": "edit",
            "replacefilecontent": "edit",
            "multireplacefilecontent": "edit",
            "deletefile": "delete",
        }.get(name.lower().replace("_", ""))
        relative = None
        if op and isinstance(args, dict):
            params = {str(k).lower().replace("_", ""): v for k, v in args.items()}
            filename = next(
                (
                    params[k]
                    for k in (
                        "path",
                        "filepath",
                        "absolutepath",
                        "targetfile",
                        "filename",
                        "file",
                    )
                    if isinstance(params.get(k), str)
                ),
                None,
            )
            if filename:
                relative = self._relative(filename)
        self.add(
            "tool_call",
            name=name,
            call_id=str(call_id) if call_id is not None else None,
            arguments=args,
            read_set_unknown=relative is None,
        )
        if relative:
            self.add("file_effect", op=op, path=relative)

    def _relative(self, name: str) -> str | None:
        cls = (
            PureWindowsPath
            if PureWindowsPath(name).drive or PureWindowsPath(self.workspace).drive
            else PurePosixPath
        )
        p = cls(name.replace("\\", "/"))
        if p.is_absolute():
            try:
                p = p.relative_to(cls(self.workspace))
            except ValueError:
                return None
        if p.anchor or not p.parts or ".." in p.parts:
            return None
        return p.as_posix()

    def result(self, call_id: Any, output: Any) -> None:
        self.add(
            "tool_result",
            call_id=str(call_id) if call_id is not None else None,
            output=output,
        )

    def raw(self, record: Any) -> None:
        self.add("raw", record=record)

    def finish(self) -> Episode:
        if not self.events:
            raise ValueError("Empty trace")
        digest = hashlib.sha256(self.data).hexdigest()
        return Episode.model_validate(
            {
                "episode_id": f"{self.name}-{digest[:16]}",
                "source": {
                    "agent": self.name,
                    "agent_version": self.version,
                    "sha256": digest,
                },
                "started_at": self.started,
                "events": self.events,
            }
        )
