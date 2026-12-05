"""Inventory, verify and restore the files that define a Codex harness."""

import subprocess
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ..snapshot import (
    canonical,
    digest,
    discover_roots,
    json_file,
    load_manifest,
    plain_files,
    record_file,
    restore_tree,
    safe_file,
    save_snapshot,
    write_bytes,
)
from .process import codex_executable

__all__ = [
    "canonical",
    "codex_version",
    "digest",
    "discover_roots",
    "json_file",
    "load_manifest",
    "plain_files",
    "restore",
    "safe_file",
    "snapshot",
    "write_bytes",
]


def codex_version() -> str:
    try:
        result = subprocess.run(
            [codex_executable(), "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=20,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Codex CLI version query timed out") from exc
    if result.returncode:
        raise ValueError("Could not identify the installed Codex CLI version")
    return result.stdout.decode("utf-8", errors="replace").strip()


def _paths(scope: str, root: Path) -> Iterator[Path]:
    directories: tuple[str, ...]
    top = ("AGENTS.md", "AGENTS.override.md")
    if scope == "user":
        yield from plain_files(root / ".agents" / "skills")
        return
    if scope == "home":
        names = (*top, "config.toml", "hooks.json")
        directories = ("skills", "rules", "agents")
    else:
        names = (*top, ".codex/config.toml", ".codex/hooks.json")
        directories = (
            ".agents/skills",
            ".codex/skills",
            ".codex/rules",
            ".codex/agents",
        )
    for name in names:
        path = safe_file(root, name)
        if path.is_file():
            yield path
    for directory in directories:
        yield from plain_files(root / directory)


def _inventory(
    roots: dict[str, Path], objects: Path | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    items: list[dict[str, Any]] = []
    runtime: dict[str, Any] = {"model_provider": "openai"}
    for scope, root in roots.items():
        for path in _paths(scope, root):
            data = path.read_bytes()
            name = path.relative_to(root).as_posix()
            is_config = name in {"config.toml", ".codex/config.toml"}
            connector_reference = False
            if is_config:
                config = tomllib.loads(data.decode("utf-8-sig"))
                servers = config.get("mcp_servers", {})
                if not isinstance(servers, dict):
                    raise ValueError(
                        "mcp_servers must be a table of connector definitions"
                    )
                public_mcp_fields = {
                    "command",
                    "enabled",
                    "startup_timeout_sec",
                    "tool_timeout_sec",
                    "env_vars",
                }
                connector_reference = any(
                    key in config
                    for key in ("model_providers", "credential_store", "notify")
                ) or any(
                    not isinstance(server, dict) or set(server) - public_mcp_fields
                    for server in servers.values()
                )
                for key in (
                    "model",
                    "model_provider",
                    "model_reasoning_effort",
                    "model_verbosity",
                    "service_tier",
                ):
                    if isinstance(config.get(key), str):
                        runtime[key] = config[key]
                if config.get("profile"):
                    raise ValueError(
                        "Use a standalone config with the selected profile resolved"
                    )
            items.append(
                record_file(
                    scope, name, data, objects, reference_only=connector_reference
                )
            )
    return items, runtime


def snapshot(
    out: Path, home: Path, project: Path, user: Path | None = None
) -> dict[str, Any]:
    return save_snapshot(
        out,
        discover_roots(home, project, user),
        _inventory,
        harness="codex",
        version=codex_version(),
        credentials=["CODEX_HOME/auth.json", "CODEX_API_KEY"],
    )


def restore(directory: Path, roots: dict[str, Path]) -> dict[str, Any]:
    return restore_tree(directory, roots, _inventory, _managed)


def _managed(scope: str, name: str) -> bool:
    if scope == "user":
        return name.startswith(".agents/skills/")
    if name in {"AGENTS.md", "AGENTS.override.md"}:
        return True
    if scope == "home":
        return name in {"config.toml", "hooks.json"} or name.startswith(
            ("skills/", "agents/", "rules/")
        )
    return name in {".codex/config.toml", ".codex/hooks.json"} or name.startswith(
        (".codex/skills/", ".agents/skills/", ".codex/rules/", ".codex/agents/")
    )
