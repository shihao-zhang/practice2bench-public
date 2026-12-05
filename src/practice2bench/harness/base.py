"""Common contracts. Trace import and document execution are separate capabilities."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from practice2bench.episode.models import Episode


class CapabilityUnavailable(ValueError):
    kind = "capability_unavailable"


class VersionMismatch(ValueError):
    kind = "harness_version_mismatch"


@dataclass(frozen=True)
class SandboxCapability:
    write_boundary: bool = False
    network_restricted: bool = False
    mechanism: str | None = None


@dataclass(frozen=True)
class Invocation:
    text: str
    actual_model: str | None = None
    usage: dict[str, Any] | None = None


class Harness(Protocol):
    name: str
    default_provider: str

    def identify(self) -> str | None: ...
    def default_home(self) -> Path: ...
    def snapshot(
        self, out: Path, home: Path, project: Path, user: Path | None = None
    ) -> dict[str, Any]: ...
    def restore(
        self, directory: Path, home: Path, project: Path, user: Path | None = None
    ) -> dict[str, Any]: ...
    def instruction_files(self, manifest: dict[str, Any]) -> list[dict[str, Any]]: ...
    def sandbox_capability(self) -> SandboxCapability: ...


@runtime_checkable
class TraceImporter(Protocol):
    def import_trace(self, path: Path) -> Episode: ...


@runtime_checkable
class DocumentHarness(Protocol):
    def run(
        self,
        prompt: bytes,
        schema: dict[str, Any],
        work: Path,
        timeout: float,
        *,
        runtime: dict[str, Any],
    ) -> Invocation: ...


def check_version(harness: Harness, expected: str | None) -> str:
    actual = harness.identify()
    if actual is None:
        raise CapabilityUnavailable(f"{harness.name} executable unavailable")
    if expected is not None and expected != actual:
        raise VersionMismatch(
            f"{harness.name} version changed since the snapshot, take a fresh snapshot"
        )
    return actual


def provider_for(harness: Harness, runtime: dict[str, Any]) -> str:
    # Adapters for routers can use the selected model to identify the recipient.
    provider = getattr(harness, "provider_for", None)
    if callable(provider):
        return str(provider(runtime))
    return str(runtime.get("model_provider", harness.default_provider))
