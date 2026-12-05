"""Invoke headless Codex using explicit document inputs and a clean user profile."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ..base import Invocation


class CodexError(ValueError):
    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


def codex_executable() -> str:
    cli = shutil.which("codex")
    if cli is None:
        raise CodexError("codex_missing")
    if os.name == "nt" and Path(cli).suffix.lower() in {".cmd", ".bat"}:
        # Calling the native binary instead of the npm shim ensures that the
        # process we terminate on a timeout is the actual Codex process.
        candidates = sorted(
            Path(cli).parent.glob(
                "node_modules/@openai/codex/node_modules/@openai/codex-win32-*/vendor/*/bin/codex.exe"
            )
        )
        if len(candidates) == 1:
            return str(candidates[0])
    return cli


def invoke(
    prompt: bytes,
    schema: dict[str, Any],
    work: Path,
    timeout: float,
    *,
    runtime: dict[str, Any] | None = None,
    mcp: dict[str, Any] | None = None,
) -> Invocation:
    runtime = dict(runtime or {})
    if runtime.pop("model_provider", "openai") != "openai":
        raise CodexError("unsupported_model_provider")
    fields = {"model", "model_reasoning_effort", "service_tier", "model_verbosity"}
    if runtime.keys() - fields or not all(isinstance(v, str) for v in runtime.values()):
        raise CodexError("unsupported_runtime_configuration")
    cli = codex_executable()
    original = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    with tempfile.TemporaryDirectory(prefix="p2b-codex-") as tmp:
        home = Path(tmp)
        state = home / ".codex"
        state.mkdir()
        auth = original / "auth.json"
        if not os.environ.get("CODEX_API_KEY") and auth.is_file():
            try:
                os.link(auth, state / "auth.json")
            except OSError as exc:
                raise CodexError("credential_reference_unavailable") from exc
        env = {
            key: value
            for key, value in os.environ.items()
            if key.upper()
            in {
                "PATH",
                "PATHEXT",
                "SYSTEMROOT",
                "WINDIR",
                "COMSPEC",
                "TEMP",
                "TMP",
                "LANG",
                "LC_ALL",
                "SSL_CERT_FILE",
                "SSL_CERT_DIR",
                "CODEX_API_KEY",
                "OPENAI_API_KEY",
                "HTTPS_PROXY",
                "HTTP_PROXY",
                "NO_PROXY",
                "CODEX_SANDBOX_NETWORK_DISABLED",
            }
        }
        env.update(
            HOME=str(home),
            USERPROFILE=str(home),
            CODEX_HOME=str(state),
            APPDATA=str(home / "AppData" / "Roaming"),
            LOCALAPPDATA=str(home / "AppData" / "Local"),
            XDG_CONFIG_HOME=str(home / ".config"),
            XDG_DATA_HOME=str(home / ".local" / "share"),
        )
        response_schema = home / "response.json"
        response_schema.write_text(json.dumps(schema), encoding="utf-8")
        cmd = [
            cli,
            "--no-daemon",
            "-a",
            "never",
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--color",
            "never",
            "--output-schema",
            str(response_schema),
            "-c",
            'model_provider="openai"',
            "-c",
            "project_doc_max_bytes=0",
            "-c",
            "skills.include_instructions=false",
            "-c",
            "skills.bundled.enabled=false",
            "-c",
            'web_search="disabled"',
            "-c",
            'shell_environment_policy.inherit="none"',
        ]
        if mcp:
            for field in ("command", "args"):
                cmd.extend(
                    [
                        "-c",
                        "mcp_servers.p2b."
                        + field
                        + "="
                        + json.dumps(mcp[field], ensure_ascii=False),
                    ]
                )
            cmd.extend(
                [
                    "-c",
                    "mcp_servers.p2b.required=true",
                    "-c",
                    'mcp_servers.p2b.default_tools_approval_mode="approve"',
                ]
            )
        for key, value in sorted(runtime.items()):
            cmd.extend(["-c", key + "=" + json.dumps(value)])
        for feature in (
            "apps",
            "hooks",
            "plugins",
            "shell_tool",
            "unified_exec",
            "computer_use",
            "browser_use",
            "view_image",
            "skill_search",
            "image_generation",
            "multi_agent",
            "multi_agent_v2",
            "memories",
        ):
            cmd.extend(["--disable", feature])
        cmd.extend(["--enable", "skip_host_skill_discovery", "-"])
        try:
            if mcp is not None:
                from practice2bench.workspace.process import run_tree

                run = run_tree(cmd, cwd=work, env=env, input=prompt, timeout=timeout)
            else:
                run = subprocess.run(
                    cmd,
                    cwd=work,
                    env=env,
                    input=prompt,
                    capture_output=True,
                    timeout=timeout,
                    check=False,
                )
        except OSError as exc:
            raise CodexError("codex_unavailable") from exc
        if run.returncode:
            errors = run.stderr.lower()
            if b"429" in errors or b"rate limit" in errors:
                raise CodexError("rate_limited")
            if (
                b"401" in errors
                or b"not logged in" in errors
                or b"unauthorized" in errors
            ):
                raise CodexError("authentication_failed")
            if b"connection" in errors or b"error sending request" in errors:
                raise CodexError("connection_failed")
            raise CodexError("codex_error")
        text = run.stdout.decode("utf-8", errors="replace").strip()
        header = run.stderr.decode("utf-8", errors="replace").split("--------", 2)
        model = (
            re.search(r"(?m)^model:\s*([^\s]+)\s*$", header[1])
            if len(header) == 3
            else None
        )
        usage = reported_usage(run.stderr)
        return Invocation(text, model.group(1) if model else None, usage)


def reported_usage(stderr: bytes) -> dict[str, int] | None:
    # Human-readable exec output ends with a token total on CLI releases
    # that report usage. Ignore intermediate tool output and absent totals.
    match = re.search(rb"(?:^|\n)tokens used\s*\n([\d,]+)\s*\Z", stderr)
    return {"total_tokens": int(match[1].replace(b",", b""))} if match else None


def invoke_document(
    prompt: bytes,
    schema: dict[str, Any],
    work: Path,
    timeout: float,
    *,
    runtime: dict[str, Any] | None = None,
) -> str:
    return invoke(prompt, schema, work, timeout, runtime=runtime).text
