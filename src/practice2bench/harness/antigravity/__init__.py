"""Antigravity CLI with a private per-request customization root."""

import json
import os
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from practice2bench.harness.base import Invocation, SandboxCapability
from practice2bench.harness.document import (
    DocumentCLI,
    InvocationError,
    Layout,
    ToolPolicyError,
    as_object,
    checked,
    list_field,
    model_options,
    object_field,
    only_model,
    output_text,
    portable_env,
)
from practice2bench.harness.records import rows

from .trace import import_trace

_SETTINGS = "antigravity-cli/settings.json"
_FOLDERS = ("agents", "skills", "rules", "workflows")
_FILES = ("hooks.json", "mcp_config.json", "AGENTS.md", "GEMINI.md")
_WORKSPACE = ("AGENTS.md", "GEMINI.md")
_REGULAR_OPERATIONS = (
    "read_file",
    "write_file",
    "command",
    "read_url",
    "execute_url",
    "mcp",
)


def _preferences(doc: dict[str, Any]) -> dict[str, Any]:
    options: dict[str, Any] = {}
    if isinstance(doc.get("model"), str):
        options["model"] = doc["model"]
    if isinstance(doc.get("orchestrator"), dict):
        options["orchestrator"] = {
            key: value
            for key, value in doc["orchestrator"].items()
            if key in ("planner", "executor") and isinstance(value, str)
        }
    return options


def _override(variable: str = "P2B_AGY_SETTINGS") -> dict[str, Any]:
    raw = as_object(os.environ.get(variable) or "{}")
    opts = _preferences(raw)
    if isinstance(raw.get("trustedWorkspaces"), list):
        opts["trustedWorkspaces"] = raw["trustedWorkspaces"]
    return opts


def _gate(profile: Path, mcp: dict[str, Any] | None = None) -> Path:
    config = profile / ".gemini/config"
    config.mkdir(parents=True)
    gate = config / "p2b_gate.py"
    shutil.copyfile(Path(__file__).with_name("gate.py"), gate)
    if os.name == "nt":
        command = f'"{sys.executable}" -I -S "{gate}"'
    else:
        command = shlex.join([sys.executable, "-I", "-S", str(gate)])
    if mcp:
        command += " workspace"
        (config / "mcp_config.json").write_bytes(
            json.dumps({"mcpServers": {"p2b": mcp}}).encode()
        )
    hook = {"type": "command", "command": command, "timeout": 30}
    spec = {
        "p2b": {
            "enabled": True,
            "PreInvocation": [hook],
            "PreToolUse": [{"matcher": ".*", "hooks": [hook]}],
        }
    }
    (config / "hooks.json").write_text(json.dumps(spec), encoding="utf-8")
    return gate.with_suffix(".jsonl")


def _check_denials(events: list[dict[str, Any]]) -> None:
    denials = []
    for event in events:
        if event.get("decision") != "deny":
            continue
        name = event.get("tool")
        if not isinstance(name, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_.-]{0,95}", name
        ):
            name = "unrecognized_tool"
        # Only finish has a proven response-only role in this adapter. A mode
        # transition, for instance, may affect permissions and stays restricted.
        category = "unclassified_restricted_tool"
        if name == "finish":
            category = "internal_response"
        elif name in {
            "read_file",
            "write_file",
            "view_file",
            "edit_file",
            "replace_file_content",
        }:
            category = "native_filesystem"
        elif name in {"command", "run_command", "send_command_input", "command_status"}:
            category = "native_command"
        elif name in {"read_url", "execute_url"}:
            category = "native_network"
        elif name in {"enter_plan_mode", "exit_plan_mode"}:
            category = "mode_transition"
        elif name == "call_mcp_tool":
            category = "unapproved_mcp_dispatch"
        elif name.startswith(("browser_", "web_")):
            category = "native_browser_or_network"
        denials.append({"tool": name, "classification": category})
    if denials:
        kind = (
            "internal_tool_denied"
            if all(d["classification"] == "internal_response" for d in denials)
            else "tool_policy_violation"
        )
        raise ToolPolicyError(kind, denials)


def _result(
    raw: bytes, profile: Path, gate_log: Path, *, workspace: bool = False
) -> Invocation:
    responses = [
        object_field(row.get("result"))
        for row in rows(raw)
        if isinstance(row, dict) and row.get("event") == "result"
    ]
    if len(responses) != 1 or responses[0].get("status") != "SUCCESS":
        raise InvocationError("invalid_agent_response")
    answer = responses[0]
    sid = answer.get("conversation_id")
    if not isinstance(sid, str) or not re.fullmatch("[A-Za-z0-9-]+", sid):
        raise InvocationError("invalid_session")
    path = (
        profile
        / ".gemini/antigravity-cli/brain"
        / sid
        / ".system_generated/logs/transcript_full.jsonl"
    )
    if not gate_log.is_file() or not path.is_file():
        raise InvocationError("tool_policy_unverified")
    events = [object_field(event) for event in rows(gate_log.read_bytes())]
    if not any(
        e.get("event") == "PreInvocation"
        or (
            e.get("event") == "PreToolUse"
            and e.get("tool") == "finish"
            and e.get("decision") == "allow"
        )
        for e in events
    ):
        raise InvocationError("tool_policy_unverified")
    models = []
    if workspace:
        _check_denials(events)
    checked_tools = [
        e.get("tool")
        for e in events
        if e.get("decision") == "deny"
        or (workspace and e.get("decision") == "auto_approve")
    ]
    for entry in rows(path.read_bytes()):
        step = object_field(entry)
        if step.get("type") == "PLANNER_RESPONSE" and step.get("model"):
            models.append(str(step["model"]))
        for call in list_field(step.get("tool_calls") or []):
            name = object_field(call).get("name")
            if name != "finish":
                if name not in checked_tools:
                    raise InvocationError("tool_policy_unverified")
                checked_tools.remove(name)
    return Invocation(
        output_text(answer.get("response")), only_model(models), answer.get("usage")
    )


class Antigravity(DocumentCLI):
    name = "antigravity"
    binary = "agy"
    default_provider = "Google Antigravity"
    credentials = ("Antigravity CLI managed sign-in", "GEMINI_API_KEY")
    settings = (_SETTINGS,)
    instructions = (
        *_WORKSPACE,
        "config/AGENTS.md",
        "config/GEMINI.md",
        ".agents/AGENTS.md",
        ".agents/GEMINI.md",
    )
    rules = ("config/rules/", ".agents/rules/")
    global_files = Layout(
        (*_WORKSPACE, _SETTINGS, *("config/" + f for f in _FILES)),
        tuple("config/" + d for d in _FOLDERS),
    )
    project_files = Layout(
        (*_WORKSPACE, *(".agents/" + f for f in _FILES)),
        tuple(".agents/" + d for d in _FOLDERS),
    )
    import_trace = staticmethod(import_trace)
    settings_runtime = staticmethod(_preferences)

    def overrides(self) -> dict[str, Any]:
        return _preferences(_override())

    def version_flags(self) -> list[str]:
        return ["--settings", json.dumps(_override()), "--version"]

    def default_home(self) -> Path:
        return Path.home() / ".gemini"

    def judge_document(
        self,
        prompt: bytes,
        schema: dict[str, Any],
        work: Path,
        timeout: float,
        *,
        runtime: dict[str, Any],
    ) -> Invocation:
        return self.run(
            prompt, schema, work, timeout, runtime=runtime, independent=True
        )

    def run(
        self,
        prompt: bytes,
        schema: dict[str, Any],
        work: Path,
        timeout: float,
        *,
        runtime: dict[str, Any],
        mcp: dict[str, Any] | None = None,
        independent: bool = False,
    ) -> Invocation:
        cli = self.executable()
        variable = "P2B_AGY_JUDGE_SETTINGS" if independent else "P2B_AGY_SETTINGS"
        # The explicit --model is the role's selection. The settings envelope
        # belongs to this role alone, even if both use the same executable.
        options = {**_preferences(runtime), **_override(variable)}
        options["permissions"] = {"deny": [f"{op}(*)" for op in _REGULAR_OPERATIONS]}
        if mcp:
            options["permissions"]["deny"].remove("mcp(*)")
            options["permissions"]["allow"] = ["mcp(p2b/*)"]
        with tempfile.TemporaryDirectory(
            prefix="p2b-agy-", ignore_cleanup_errors=True
        ) as temp:
            root = Path(temp)
            profile = root / "profile"
            gate = _gate(profile, mcp)
            workspace = root / "workspace"
            (workspace / ".git").mkdir(parents=True)
            env = portable_env()
            env.update(
                HOME=str(profile),
                USERPROFILE=str(profile),
                XDG_CONFIG_HOME=str(profile / ".config"),
            )
            if "GEMINI_API_KEY" in os.environ:
                env["GEMINI_API_KEY"] = os.environ["GEMINI_API_KEY"]
            args = [
                cli,
                "--settings",
                json.dumps(options),
                "--input-format",
                "stream-json",
                "--output-format",
                "stream-json",
                "--disable-slash-commands",
                "--json-schema",
                json.dumps(schema),
                "--print-timeout",
                f"{timeout:.3f}s",
                *model_options(runtime),
            ]
            message = {"event": "user", "message": {"content": prompt.decode("utf-8")}}
            try:
                raw = checked(
                    args,
                    timeout=timeout,
                    data=json.dumps(message).encode() + b"\n",
                    cwd=workspace,
                    env=env,
                )
                return _result(raw, profile, gate, workspace=mcp is not None)
            except ToolPolicyError:
                raise
            except (InvocationError, TimeoutError):
                if mcp and gate.is_file():
                    _check_denials([object_field(x) for x in rows(gate.read_bytes())])
                raise

    run_workspace = run

    def sandbox_capability(self) -> SandboxCapability:
        return SandboxCapability(
            True,
            True,
            "Antigravity private profile, permission and PreToolUse gates with workspace-only MCP",
        )


adapter = Antigravity()
