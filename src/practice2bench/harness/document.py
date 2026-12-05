"""File inventories and subprocess primitives shared by document harnesses."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from practice2bench.harness.base import CapabilityUnavailable, SandboxCapability
from practice2bench.harness.snapshot import (
    discover_roots,
    load_manifest,
    plain_files,
    record_file,
    restore_tree,
    safe_file,
    save_snapshot,
)
from practice2bench.workspace.process import run_tree


class InvocationError(ValueError):
    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


class ToolPolicyError(InvocationError):
    def __init__(self, kind: str, denials: list[dict[str, str]]) -> None:
        super().__init__(kind)
        self.denials = denials


def checked(
    command: list[str],
    *,
    timeout: float,
    data: bytes = b"",
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> bytes:
    if timeout <= 0:
        raise TimeoutError("timeout")
    try:
        result = run_tree(
            command,
            input=data,
            timeout=timeout,
            cwd=cwd or Path.cwd(),
            env=env if env is not None else portable_env(),
        )
    except subprocess.TimeoutExpired:
        raise TimeoutError("timeout") from None
    except OSError:
        raise InvocationError("harness_unavailable") from None
    if result.returncode:
        # Diagnostics can contain private messages. Expose a category only.
        error = (result.stderr + result.stdout).lower()
        if any(
            marker in error
            for marker in (
                b'"status":429',
                b"rate_limit",
                b"rate limit",
                b"free-limit",
                b"quota exceeded",
                b"model quota",
                b"quota limit",
                b"resource_exhausted",
            )
        ):
            raise InvocationError("rate_limited")
        if any(
            marker in error
            for marker in (
                b"not logged in",
                b"auth login",
                b"unauthorized",
                b"api key required",
                b"authentication failed",
            )
        ):
            raise InvocationError("authentication_failed")
        if b"timed out" in error or b"print timeout" in error:
            raise TimeoutError("timeout")
        raise InvocationError("harness_error")
    return result.stdout


def as_object(data: bytes | str) -> dict[str, Any]:
    try:
        obj = json.loads(data)
    except ValueError:
        raise InvocationError("invalid_agent_response") from None
    return object_field(obj)


def object_field(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvocationError("invalid_agent_response")
    return value


def list_field(value: object) -> list[Any]:
    if not isinstance(value, list):
        raise InvocationError("invalid_agent_response")
    return value


def output_text(value: Any) -> str:
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, str) and value.strip():
        text = value.strip()
        wrapped = re.fullmatch(
            r"\x60\x60\x60(?:json)?\s*\n(.+)\n\x60\x60\x60", text, flags=re.DOTALL
        )
        return wrapped.group(1) if wrapped else text
    raise InvocationError("invalid_agent_response")


def only_model(models: list[str]) -> str | None:
    identities = {s for s in models if s}
    return next(iter(identities)) if len(identities) == 1 else None


def model_options(runtime: dict[str, Any]) -> list[str]:
    value = runtime.get("model")
    if value in (None, "unpinned"):
        return []
    if not isinstance(value, str) or not value.strip() or value.startswith("-"):
        raise ValueError("Invalid model name")
    return ["--model", value]


def remaining(deadline: float) -> float:
    return max(0.0, deadline - time.monotonic())


def local_endpoint(value: object) -> str:
    """An explicit loopback endpoint can use a credential-free local profile."""
    if not isinstance(value, str) or any(c.isspace() for c in value):
        raise ValueError("Invalid local endpoint")
    url = urlsplit(value)
    if (
        url.scheme not in ("http", "https")
        or url.hostname not in ("127.0.0.1", "::1")
        or url.username is not None
        or url.password is not None
        or url.query
        or url.fragment
        or url.path.rstrip("/") not in ("", "/v1")
    ):
        raise ValueError("Expected a numeric loopback URL with no credentials")
    return value.rstrip("/")


def isolate_local_provider(env: dict[str, str], home: Path) -> None:
    for key in (
        "HOME",
        "USERPROFILE",
        "XDG_DATA_HOME",
        "XDG_CONFIG_HOME",
        "XDG_STATE_HOME",
        "XDG_CACHE_HOME",
        "APPDATA",
        "LOCALAPPDATA",
    ):
        env[key] = str(home)
    for key in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        env.pop(key, None)
    env["NO_PROXY"] = "127.0.0.1,::1"


def portable_env() -> dict[str, str]:
    common = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "LANG",
        "LC_ALL",
        "TEMP",
        "TMP",
        "TMPDIR",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_STATE_HOME",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "NODE_EXTRA_CA_CERTS",
        "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS",
        "SYSTEMDRIVE",
    }
    return {k: v for k, v in os.environ.items() if k.upper() in common}


def json_settings(data: bytes, path: str) -> dict[str, Any]:
    text = data.decode("utf-8-sig")
    if path.endswith(".jsonc"):
        # Preserve quoted strings while removing comments and trailing commas.
        text = re.sub(
            r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/',
            lambda m: m.group(1) or "",
            text,
            flags=re.DOTALL,
        )
        text = re.sub(
            r'("(?:\\.|[^"\\])*")|,(?=\s*[\]}])', lambda m: m.group(1) or "", text
        )
    try:
        value = json.loads(text)
    except ValueError:
        raise ValueError(f"Invalid configuration: {path}") from None
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")  # noqa: TRY004
    return value


@dataclass(frozen=True)
class Layout:
    files: tuple[str, ...] = ()
    folders: tuple[str, ...] = ()

    def allows(self, name: str) -> bool:
        if (
            Path(name)
            .name.lower()
            .startswith((".env", "auth.", "credential", ".credential"))
        ):
            return False
        return name in self.files or any(
            name.startswith(folder + "/") for folder in self.folders
        )


class DocumentCLI:
    name: str
    binary: str
    package: str = ""
    default_provider: str
    credentials: tuple[str, ...]
    global_files = Layout()
    user_files = Layout()
    project_files = Layout()
    settings: tuple[str, ...] = ()
    instructions: tuple[str, ...] = ()
    rules: tuple[str, ...] = ()

    def executable(self) -> str:
        location = shutil.which(self.binary)
        if location is None:
            raise CapabilityUnavailable(f"{self.binary} not found on PATH")
        launcher = Path(location).resolve()
        if os.name == "nt" and launcher.suffix.lower() in (".cmd", ".bat"):
            if self.package:
                for modules in (
                    launcher.parent.parent,
                    launcher.parent / "node_modules",
                ):
                    native = modules / self.package / "bin" / f"{self.binary}.exe"
                    if native.is_file():
                        return str(native)
            raise CapabilityUnavailable(f"Install the native {self.binary} executable")
        return str(launcher)

    def version_flags(self) -> list[str]:
        return ["--version"]

    def identify(self) -> str | None:
        if shutil.which(self.binary) is None:
            return None
        output = checked([self.executable(), *self.version_flags()], timeout=60)
        version = output.decode("utf-8").strip()
        if not re.search(r"\d+\.\d+\.\d+", version):
            raise InvocationError("unrecognized_version")
        return version

    def layout(self, scope: str) -> Layout:
        if scope == "home":
            return self.global_files
        if scope == "user":
            return self.user_files
        return self.project_files

    def settings_runtime(self, doc: dict[str, Any]) -> dict[str, Any]:
        model = doc.get("model")
        return {"model": model} if isinstance(model, str) and model else {}

    def overrides(self) -> dict[str, Any]:
        return {}

    def inventory(
        self, roots: dict[str, Path], objects: Path | None
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        items = []
        runtime: dict[str, Any] = {"model_provider": self.default_provider}
        seen: set[Path] = set()
        for scope, root in roots.items():
            layout = self.layout(scope)
            paths = [safe_file(root, name) for name in layout.files]
            for folder in layout.folders:
                paths.extend(plain_files(safe_file(root, folder)))
            for path in paths:
                name = path.relative_to(root).as_posix()
                if path in seen or not path.is_file() or not layout.allows(name):
                    continue
                seen.add(path)
                data = path.read_bytes()
                reference = False
                if name in self.settings:
                    doc = json_settings(data, name)
                    runtime.update(self.settings_runtime(doc))
                    reference = bool(
                        set(doc)
                        & {
                            "env",
                            "providers",
                            "provider",
                            "mcpServers",
                            "mcp",
                            "apiKeyHelper",
                        }
                    )
                reference = reference or name.endswith(("mcp.json", "mcp_config.json"))
                items.append(
                    record_file(scope, name, data, objects, reference_only=reference)
                )
        runtime.update(self.overrides())
        return items, runtime

    def snapshot(
        self, out: Path, home: Path, project: Path, user: Path | None = None
    ) -> dict[str, Any]:
        version = self.identify()
        if version is None:
            raise CapabilityUnavailable(f"{self.binary} not installed")
        return save_snapshot(
            out,
            discover_roots(home, project, user),
            self.inventory,
            harness=self.name,
            version=version,
            credentials=list(self.credentials),
        )

    def restore(
        self, directory: Path, home: Path, project: Path, user: Path | None = None
    ) -> dict[str, Any]:
        if load_manifest(directory)["agent"] != self.name:
            raise ValueError("Snapshot belongs to a different harness")
        return restore_tree(
            directory,
            discover_roots(home, project, user),
            self.inventory,
            lambda scope, name: self.layout(scope).allows(name),
        )

    def instruction_files(self, manifest: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            item
            for item in manifest["files"]
            if item["path"] in self.instructions
            or item["path"].endswith("/SKILL.md")
            or any(
                item["path"].startswith(prefix) and item["path"].endswith(".md")
                for prefix in self.rules
            )
        ]

    def projected_files(self) -> set[str]:
        return set(self.settings)

    def sandbox_capability(self) -> SandboxCapability:
        return SandboxCapability()
