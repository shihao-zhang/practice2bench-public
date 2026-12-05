"""Connect an isolated workspace to the actual harness's tool loop."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from practice2bench.harness.base import CapabilityUnavailable, Harness, Invocation
from practice2bench.taskpack.storage import bundled_path

from .python_worker import PythonWorker
from .server import MAX_BYTES, MAX_CALLS, BoundaryViolation, tools_for


@dataclass
class Delivery:
    files: dict[str, str]
    invocation: Invocation


@runtime_checkable
class WorkspaceHarness(Protocol):
    def run_workspace(
        self,
        prompt: bytes,
        schema: dict[str, Any],
        work: Path,
        timeout: float,
        *,
        runtime: dict[str, Any],
        mcp: dict[str, Any],
    ) -> Invocation: ...


def policy(harness: Harness, timeout: float, budget: float) -> dict[str, Any]:
    cap = harness.sandbox_capability()
    if (
        not isinstance(harness, WorkspaceHarness)
        or not cap.write_boundary
        or not cap.network_restricted
    ):
        raise CapabilityUnavailable(
            f"{harness.name}: verified workspace isolation required ({cap.mechanism})"
        )
    worker = PythonWorker.configure()
    return {
        "mode": "sandboxed",
        "mechanism": cap.mechanism,
        "tools": [item["name"] for item in tools_for(worker)],
        "python_image": worker.image if worker else None,
        "writes": ["scratch/", "artifacts/"],
        "network": False,
        "timeout_seconds": timeout,
        "batch_budget_seconds": budget,
        "max_tool_calls": MAX_CALLS,
        "max_file_bytes": MAX_BYTES,
        "disclosure": "The initial prompt names material files. Tool results, including requested file contents and query rows, enter the model conversation. Actual calls are in tool-events.jsonl.",
    }


def workspace_prompt(payload: dict[str, Any], names: list[str]) -> None:
    payload["materials"] = ["materials/" + name for name in payload["materials"]]
    payload["deliverables"] = ["artifacts/" + name for name in names]
    payload["request"] = (
        "Complete the task using the p2b workspace MCP tools. Use read_file(path) to read the listed materials. "
        "For CSV input call run_sql with path set to the listed CSV path and query set to 'SELECT * FROM data'. "
        "Use FROM data in further queries. Its columns are the header names. "
        "Save your answer with write_file(path, text), using the exact deliverable path listed here. "
        "After the tool confirms the save, return a brief completion summary."
    )


def events(log: Path) -> list[dict[str, Any]]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text("utf-8").splitlines()]


def perform(
    harness: Harness,
    prompt: bytes,
    work: Path,
    log: Path,
    timeout: float,
    runtime: dict[str, Any],
    names: list[str],
) -> Delivery:
    policy(harness, timeout, timeout)
    if not isinstance(harness, WorkspaceHarness):
        raise CapabilityUnavailable(harness.name)
    deadline = time.monotonic() + timeout
    worker = PythonWorker.configure()
    mcp = {
        "command": sys.executable,
        "args": [
            "-IB",
            "-m",
            "practice2bench.workspace.server",
            str(work.resolve()),
            str(log.resolve()),
            str(deadline),
            *([worker.encode()] if worker else []),
        ],
    }
    schema = {
        "type": "object",
        "properties": {"summary": {"type": "string"}},
        "required": ["summary"],
        "additionalProperties": False,
    }
    # Keep the native client cwd empty, including project-specific config.
    with tempfile.TemporaryDirectory(prefix="p2b-client-") as tmp:
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("workspace tool budget")
            invocation = harness.run_workspace(
                prompt, schema, Path(tmp), remaining, runtime=runtime, mcp=mcp
            )
            if not log.exists() and not log.with_suffix(".ready").exists():
                raise CapabilityUnavailable("workspace tool service did not initialize")
        finally:
            if worker:
                worker.remove()
            recorded = events(log)
            log.with_suffix(".ready").unlink(missing_ok=True)
            if any(e["status"] == "boundary_violation" for e in recorded):
                raise BoundaryViolation("boundary_violation")
            if any(e["status"] == "timeout" for e in recorded):
                raise TimeoutError("workspace tool budget")
            if any(e["status"] == "infra_error" for e in recorded):
                raise RuntimeError("workspace_worker_error")
    result = {}
    for name in names:
        p = bundled_path(work, "artifacts/" + name)
        if p.is_file():
            result[name] = p.read_text(encoding="utf-8")
    return Delivery(result, invocation)
