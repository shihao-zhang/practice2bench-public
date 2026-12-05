"""OpenCode v2 standalone CLI."""

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from practice2bench.harness.base import (
    CapabilityUnavailable,
    Invocation,
    SandboxCapability,
)
from practice2bench.harness.document import (
    DocumentCLI,
    InvocationError,
    Layout,
    as_object,
    checked,
    isolate_local_provider,
    list_field,
    local_endpoint,
    model_options,
    object_field,
    only_model,
    output_text,
    portable_env,
    remaining,
)

from .trace import import_trace

_SETTINGS = ("opencode.json", "opencode.jsonc")
_PREFIXED = tuple(".opencode/" + p for p in _SETTINGS)
_FOLDERS = ("agents", "skills", "commands", "plugins", "tools", "themes")
_PROVIDER_ENV = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "google": "GOOGLE_GENERATIVE_AI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "opencode": "OPENCODE_API_KEY",
}


def _parameters(schema: dict[str, Any], mcp: dict[str, Any] | None) -> dict[str, Any]:
    permissions = [{"action": "*", "resource": "*", "effect": "deny"}]
    servers = {}
    if mcp:
        servers["p2b"] = {"type": "local", "command": [mcp["command"], *mcp["args"]]}
        permissions.append({"action": "p2b_*", "resource": "*", "effect": "allow"})
    return {
        "permissions": permissions,
        "agents": {
            "p2b": {
                "mode": "primary",
                "description": "Evaluate one task",
                "permissions": permissions,
                "system": (
                    "Use p2b MCP tools to read task files, run queries and write the named files. You must call write_file once for each deliverable before finishing. Only after the tool confirms the save, report a summary. "
                    if mcp
                    else ""
                )
                + "Your final message must be JSON matching this schema. "
                + json.dumps(schema, ensure_ascii=False),
            }
        },
        "mcp": {"servers": servers},
    }


def _events(output: bytes, allow_tools: bool) -> tuple[str, str]:
    session = None
    chunks: list[str] = []
    for line in output.splitlines():
        if not line.strip():
            continue
        item = as_object(line)
        sid = item.get("sessionID")
        if sid and session and sid != session:
            raise InvocationError("inconsistent_session")
        if sid:
            session = sid
        part = object_field(item.get("part", {}))
        if item.get("type") == "error":
            raise InvocationError("harness_error")
        if part.get("type") in ("tool", "tool-call") and not allow_tools:
            raise InvocationError("tool_policy_violation")
        if part.get("type") == "step-start":
            chunks = []
        if part.get("type") == "text":
            body = part.get("text")
            if not isinstance(body, str):
                raise InvocationError("invalid_agent_response")
            chunks.append(body)
    if not isinstance(session, str) or not re.fullmatch(r"ses_[a-zA-Z0-9]+", session):
        raise InvocationError("invalid_session")
    return session, output_text("".join(chunks))


def _identity(export: dict[str, Any]) -> str | None:
    models = []
    for entry in list_field(export.get("messages")):
        m = object_field(entry)
        if m.get("type") == "assistant":
            actual = object_field(m.get("model", {}))
            if not actual.get("id"):
                return None
            models.append(str(actual["id"]))
    return only_model(models)


class OpenCode(DocumentCLI):
    name = "opencode"
    binary = "opencode"
    package = "@opencode/cli"
    default_provider = "OpenCode default provider"
    credentials = (
        "opencode auth login (CLI-managed data directory)",
        "provider-specific API key environment",
    )
    settings = (*_SETTINGS, *_PREFIXED)
    instructions = ("AGENTS.md", "CLAUDE.md")
    global_files = Layout((*_SETTINGS, "AGENTS.md"), _FOLDERS)
    user_files = Layout(folders=(".agents/skills",))
    project_files = Layout(
        (*instructions, *_SETTINGS, *_PREFIXED),
        (".agents/skills", *(".opencode/" + folder for folder in _FOLDERS)),
    )
    import_trace = staticmethod(import_trace)

    def default_home(self) -> Path:
        return (
            Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            / "opencode"
        )

    def provider_for(self, runtime: dict[str, Any]) -> str:
        model = str(runtime.get("model", ""))
        if model.startswith("local/") and runtime.get("local_endpoint"):
            return local_endpoint(runtime["local_endpoint"])
        return model.partition("/")[0] if "/" in model else self.default_provider

    def settings_runtime(self, doc: dict[str, Any]) -> dict[str, Any]:
        runtime = super().settings_runtime(doc)
        local = (doc.get("providers") or {}).get("local") or {}
        url = (local.get("settings") or {}).get("baseURL")
        if url:
            runtime["local_endpoint"] = local_endpoint(url)
        return runtime

    def run(
        self,
        prompt: bytes,
        schema: dict[str, Any],
        work: Path,
        timeout: float,
        *,
        runtime: dict[str, Any],
        mcp: dict[str, Any] | None = None,
    ) -> Invocation:
        deadline = time.monotonic() + timeout
        if mcp and not self.sandbox_capability().write_boundary:
            raise CapabilityUnavailable(
                "OpenCode workspace runs require WSL or a Linux container"
            )
        cli = self.executable()
        env = portable_env()
        # Keep the CLI-managed provider connection in its ordinary data store.
        env.setdefault("XDG_DATA_HOME", str(Path.home() / ".local/share"))
        key = _PROVIDER_ENV.get(self.provider_for(runtime))
        if key and key in os.environ:
            env[key] = os.environ[key]
        with tempfile.TemporaryDirectory(
            prefix="p2b-opencode-", ignore_cleanup_errors=True
        ) as tmp:
            home = Path(tmp)
            project = home / "project"
            (project / ".git").mkdir(parents=True)
            env.update(
                HOME=tmp,
                USERPROFILE=tmp,
                XDG_CONFIG_HOME=str(home / ".config"),
                XDG_STATE_HOME=str(home / "state"),
            )
            settings = _parameters(schema, mcp)
            model = str(runtime.get("model", ""))
            if runtime.get("local_endpoint") and model.startswith("local/"):
                isolate_local_provider(env, home)
                short = model.removeprefix("local/")
                settings["providers"] = {
                    "local": {
                        "name": "local",
                        "package": "@opencode/ai/providers/openai-compatible",
                        "settings": {"baseURL": self.provider_for(runtime)},
                        "models": {short: {"name": short}},
                    }
                }
            (project / "opencode.json").write_text(
                json.dumps(settings), encoding="utf-8"
            )
            command = [
                cli,
                "run",
                "--standalone",
                "--agent",
                "p2b",
                "--title",
                "p2b evaluation",
                "--archived",
                "--format",
                "json",
                *model_options(runtime),
            ]
            log = checked(
                command, timeout=remaining(deadline), data=prompt, cwd=project, env=env
            )
            sid, text = _events(log, mcp is not None)
            export = as_object(
                checked(
                    [cli, "session", "export", sid, "--standalone"],
                    timeout=remaining(deadline),
                    cwd=project,
                    env=env,
                )
            )
            info = object_field(export.get("info"))
            if info.get("id") != sid:
                raise InvocationError("inconsistent_session")
            return Invocation(text, _identity(export), info.get("tokens"))

    run_workspace = run

    def sandbox_capability(self) -> SandboxCapability:
        if sys.platform == "linux":
            if Path("/.dockerenv").is_file() or Path("/run/.containerenv").is_file():
                return SandboxCapability(
                    True,
                    True,
                    "Linux container, OpenCode deny-all permissions with workspace-only MCP",
                )
            release = Path("/proc/sys/kernel/osrelease")
            if release.exists() and "microsoft" in release.read_text().lower():
                return SandboxCapability(
                    True,
                    True,
                    "WSL, OpenCode deny-all permissions with workspace-only MCP",
                )
        return SandboxCapability(
            False, False, "OpenCode requires WSL or Linux container for workspace tools"
        )


adapter = OpenCode()
