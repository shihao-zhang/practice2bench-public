"""Codex snapshot, trace, and headless invocation capabilities."""

import os
import shutil
from pathlib import Path
from typing import Any

from practice2bench.harness.base import Invocation, SandboxCapability

from . import config, process
from .trace import import_codex


class Codex:
    name = "codex"
    default_provider = "openai"
    import_trace = staticmethod(import_codex)
    snapshot = staticmethod(config.snapshot)

    def identify(self) -> str | None:
        if not shutil.which("codex"):
            return None
        return config.codex_version()

    def default_home(self) -> Path:
        return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))

    def restore(
        self, directory: Path, home: Path, project: Path, user: Path | None = None
    ) -> dict[str, Any]:
        return config.restore(directory, config.discover_roots(home, project, user))

    def instruction_files(self, manifest: dict[str, Any]) -> list[dict[str, Any]]:
        if manifest["runtime"].get("model_provider", "openai") != "openai":
            raise ValueError("Unsupported model provider for live Codex runs")
        overrides = {
            item["scope"]
            for item in manifest["files"]
            if item["path"] == "AGENTS.override.md"
        }
        files = []
        for item in manifest["files"]:
            name = item["path"]
            if name == "AGENTS.md" and item["scope"] in overrides:
                continue
            if name in {"AGENTS.md", "AGENTS.override.md"} or name.endswith(
                "/SKILL.md"
            ):
                files.append(item)
        return files

    def projected_files(self) -> set[str]:
        return {"config.toml", ".codex/config.toml"}

    def run(
        self,
        prompt: bytes,
        schema: dict[str, Any],
        work: Path,
        timeout: float,
        *,
        runtime: dict[str, Any],
    ) -> Invocation:
        return process.invoke(prompt, schema, work, timeout, runtime=runtime)

    def run_workspace(
        self,
        prompt: bytes,
        schema: dict[str, Any],
        work: Path,
        timeout: float,
        *,
        runtime: dict[str, Any],
        mcp: dict[str, Any],
    ) -> Invocation:
        return process.invoke(prompt, schema, work, timeout, runtime=runtime, mcp=mcp)

    def sandbox_capability(self) -> SandboxCapability:
        return SandboxCapability(
            True, True, "native read-only client with workspace MCP tools"
        )


adapter = Codex()
