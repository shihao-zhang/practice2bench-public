"""Claude Code document invocation with explicit tool and MCP inventories."""

import json
import os
import tempfile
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
    local_endpoint,
    model_options,
    only_model,
    output_text,
    portable_env,
)

from .trace import import_trace

_GLOBAL = ("settings.json", "settings.local.json")
_PROJECT = (".claude/settings.json", ".claude/settings.local.json")
_FOLDERS = ("skills", "agents", "rules", "hooks", "commands")


class ClaudeCode(DocumentCLI):
    name = "claude-code"
    binary = "claude"
    package = "@anthropic-ai/claude-code"
    default_provider = "Anthropic"
    credentials = (
        "Claude Code managed sign-in",
        "ANTHROPIC_API_KEY",
        "CLAUDE_CODE_OAUTH_TOKEN",
    )
    settings = (*_GLOBAL, *_PROJECT)
    instructions = ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md")
    rules = ("rules/", ".claude/rules/")
    global_files = Layout(("CLAUDE.md", *_GLOBAL), _FOLDERS)
    project_files = Layout(
        (*instructions, *_PROJECT, ".mcp.json"), tuple(".claude/" + n for n in _FOLDERS)
    )
    import_trace = staticmethod(import_trace)

    def default_home(self) -> Path:
        return Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))

    def settings_runtime(self, doc: dict[str, Any]) -> dict[str, Any]:
        values = super().settings_runtime(doc)
        env = doc.get("env")
        if isinstance(env, dict) and "ANTHROPIC_BASE_URL" in env:
            try:
                base = local_endpoint(env["ANTHROPIC_BASE_URL"])
            except ValueError:
                values["unsupported_gateway"] = True
                return values
            if base.endswith("/v1"):
                raise ValueError("Claude Code appends /v1/messages to a base URL")
            values["local_endpoint"] = base
        return values

    def provider_for(self, runtime: dict[str, Any]) -> str:
        if runtime.get("unsupported_gateway"):
            raise CapabilityUnavailable(
                "Custom Claude Code gateway requires a supported numeric loopback endpoint"
            )
        endpoint = runtime.get("local_endpoint")
        return local_endpoint(endpoint) if endpoint else self.default_provider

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
        # Safe mode suppresses discovery while leaving sign-in with the official CLI.
        servers = {"p2b": mcp} if mcp else {}
        command = [
            self.executable(),
            "--print",
            "--output-format",
            "json",
            "--tools",
            "",
            "--disable-slash-commands",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--mcp-config",
            json.dumps({"mcpServers": servers}),
            "--setting-sources",
            "",
            "--settings",
            json.dumps({"disableAllHooks": True}),
            "--permission-mode",
            "dontAsk",
            *model_options(runtime),
        ]
        if mcp:
            command.extend(["--allowedTools", "mcp__p2b__*"])
        elif not runtime.get("local_endpoint"):
            command.append("--safe-mode")
        env = portable_env()
        env.update(
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            ENABLE_TOOL_SEARCH="false",
            CLAUDE_CODE_DISABLE_AUTO_MEMORY="1",
        )
        self.provider_for(runtime)
        with tempfile.TemporaryDirectory(
            prefix="p2b-claude-", ignore_cleanup_errors=True
        ) as tmp:
            if runtime.get("local_endpoint"):
                isolate_local_provider(env, Path(tmp))
                env.update(
                    CLAUDE_CONFIG_DIR=tmp,
                    ANTHROPIC_BASE_URL=self.provider_for(runtime),
                    ANTHROPIC_API_KEY="p2b-loopback-placeholder",
                )
                command.extend(
                    [
                        "--bare",
                        "--system-prompt",
                        (
                            "Use p2b MCP tools to read task files, run queries and write the named files. You must call write_file once for each deliverable before finishing. Only after the tool confirms the save, report a summary. "
                            if mcp
                            else ""
                        )
                        + "Your final message must be JSON matching this schema. "
                        + json.dumps(schema),
                    ]
                )
            else:
                command.extend(["--json-schema", json.dumps(schema)])
                for key in (
                    "CLAUDE_CONFIG_DIR",
                    "ANTHROPIC_API_KEY",
                    "CLAUDE_CODE_OAUTH_TOKEN",
                ):
                    if key in os.environ:
                        env[key] = os.environ[key]
            obj = as_object(
                checked(command, timeout=timeout, data=prompt, cwd=work, env=env)
            )
        if obj.get("is_error") or obj.get("subtype") != "success":
            raise InvocationError("harness_error")
        text = output_text(obj.get("structured_output", obj.get("result")))
        usage = obj.get("modelUsage")
        model = only_model(list(usage)) if isinstance(usage, dict) else None
        return Invocation(text, model, obj.get("usage"))

    run_workspace = run

    def sandbox_capability(self) -> SandboxCapability:
        return SandboxCapability(
            True, True, "Claude Code empty built-in tool set, strict workspace-only MCP"
        )


adapter = ClaudeCode()
