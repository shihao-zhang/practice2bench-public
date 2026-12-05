from __future__ import annotations

from datetime import datetime
from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    field_validator,
    model_validator,
)

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Record):
    agent: str = Field(default="unknown", pattern=r"^[a-z][a-z0-9-]*$")
    agent_version: str | None = None
    sha256: Digest


class BaseEvent(Record):
    seq: int = Field(ge=1)
    ts: datetime | None


class Message(BaseEvent):
    kind: Literal["user_message", "assistant_message"]
    text: str


class ToolCall(BaseEvent):
    kind: Literal["tool_call"] = "tool_call"
    name: str
    call_id: str | None = None
    arguments: JsonValue
    read_set_unknown: bool = False


class ToolResult(BaseEvent):
    kind: Literal["tool_result"] = "tool_result"
    call_id: str | None = None
    output: JsonValue


class FileEffect(BaseEvent):
    kind: Literal["file_effect"] = "file_effect"
    path: str
    op: Literal["read", "write", "edit", "delete"]
    content_sha256: Digest | None = None

    @field_validator("path")
    @classmethod
    def relative_path(cls, value: str) -> str:
        normalized = value.replace("\\", "/")
        p = PurePosixPath(normalized)
        if (
            not p.parts
            or p.is_absolute()
            or PureWindowsPath(value).drive
            or ".." in p.parts
        ):
            raise ValueError("file effects require a relative workspace path")
        return p.as_posix()


class Intervention(BaseEvent):
    kind: Literal["intervention"] = "intervention"
    text: str


class Raw(BaseEvent):
    kind: Literal["raw"] = "raw"
    record: JsonValue


Event = Annotated[
    Message | ToolCall | ToolResult | FileEffect | Intervention | Raw,
    Field(discriminator="kind"),
]


class Episode(Record):
    episode_id: str
    source: Source
    started_at: datetime | None
    events: list[Event]

    @model_validator(mode="after")
    def ordered_events(self) -> Self:
        if any(a.seq >= b.seq for a, b in zip(self.events, self.events[1:])):
            raise ValueError("event sequence numbers must increase")
        return self

    def summary(self) -> dict[str, str | int]:
        kinds = [e.kind for e in self.events]
        return {
            "episode_id": self.episode_id,
            "events": len(kinds),
            "messages": kinds.count("user_message") + kinds.count("assistant_message"),
            "user_messages": kinds.count("user_message"),
            "tool_calls": kinds.count("tool_call"),
            "file_effects": kinds.count("file_effect"),
            "raw": kinds.count("raw"),
        }
