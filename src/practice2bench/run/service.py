"""Run a document task in a temporary copy and retain per-run evidence."""

from __future__ import annotations

import json
import secrets
import shutil
import stat
import subprocess
import tempfile
import time
import uuid
from collections.abc import Iterator
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import yaml

from practice2bench.harness.base import (
    CapabilityUnavailable,
    DocumentHarness,
    Harness,
    Invocation,
    check_version,
    provider_for,
)
from practice2bench.harness.combo import Combo, TrialIdentity
from practice2bench.harness.document import ToolPolicyError
from practice2bench.harness.legacy import original_adapter
from practice2bench.harness.registry import get_harness
from practice2bench.harness.snapshot import (
    canonical,
    digest,
    json_file,
    plain_files,
    safe_file,
)
from practice2bench.harness.vendors import UNPINNED, model_vendor
from practice2bench.taskpack.deliverables import DEFAULT_DOCUMENT, read_deliverables
from practice2bench.taskpack.pack import validate_pack
from practice2bench.taskpack.storage import bundled_path
from practice2bench.taskpack.storage import digest as file_digest
from practice2bench.taskpack.trust import require_trusted_checks
from practice2bench.verify.judge import (
    HarnessJudge,
    Judge,
    regular_files,
    select_judge,
)
from practice2bench.verify.service import finalize_verdict, planned_judging, verify_task
from practice2bench.workspace import run as workspace


def timestamp() -> str:
    return datetime.now(UTC).isoformat()


class AgentRunner(Protocol):
    def deliver(
        self, prompt: bytes, work: Path, runtime: dict[str, Any], timeout: float
    ) -> str | dict[str, str]: ...


class DocumentRunner:
    def __init__(
        self, deliverables: list[str] | None = None, *, harness: Harness
    ) -> None:
        candidate = harness
        if not isinstance(candidate, DocumentHarness):
            raise CapabilityUnavailable(f"{candidate.name} cannot run document tasks")
        self.harness = candidate
        self.last_invocation: Invocation | None = None
        self.deliverables = deliverables or [DEFAULT_DOCUMENT]

    def deliver(
        self, prompt: bytes, work: Path, runtime: dict[str, Any], timeout: float
    ) -> str | dict[str, str]:

        legacy_document = self.deliverables == [DEFAULT_DOCUMENT]
        fields = ["document"] if legacy_document else self.deliverables
        schema = {
            "type": "object",
            "properties": {name: {"type": "string"} for name in fields},
            "required": fields,
            "additionalProperties": False,
        }
        self.last_invocation = self.harness.run(
            prompt, schema, work, timeout, runtime=runtime
        )
        raw = self.last_invocation.text
        try:
            result = json.loads(raw, object_pairs_hook=_unique_fields)
            if (
                not isinstance(result, dict)
                or set(result) != set(fields)
                or any(not isinstance(v, str) for v in result.values())
            ):
                raise ValueError("Response differs from the requested files")
        except ValueError as exc:
            raise ValueError("invalid_agent_response") from exc
        return str(result["document"]) if legacy_document else result


# Retain the pre-adapter Python name for callers of the document runner.
class CodexRunner(DocumentRunner):
    """Original explicitly named v0.1 Python entry point."""

    def __init__(self, deliverables: list[str] | None = None) -> None:
        super().__init__(deliverables, harness=original_adapter)


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate response field")
    return values


def _save_delivery(
    artifacts: Path, expected: list[str], result: str | dict[str, str]
) -> None:
    documents = {DEFAULT_DOCUMENT: result} if isinstance(result, str) else result
    if not isinstance(documents, dict) or set(documents) != set(expected):
        raise ValueError(
            "invalid_agent_response: deliverables differ from frozen filenames"
        )
    with tempfile.TemporaryDirectory(dir=artifacts.parent) as temp:
        stage = Path(temp) / "files"
        stage.mkdir()
        for name in expected:
            content = documents[name]
            if not isinstance(content, str) or "\x00" in content:
                raise ValueError("invalid_agent_response: expected UTF-8 documents")
            path = bundled_path(stage, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode("utf-8"))
        stage.rename(artifacts)


@dataclass
class Inputs:
    instruction: str
    materials: dict[str, str]
    conversation: list[dict[str, Any]]
    configuration: dict[str, str]
    manifest: dict[str, Any]
    task: dict[str, Any]
    combo: Combo
    runtime: dict[str, Any]
    adapter: Harness
    deliverables: list[str] = field(default_factory=lambda: [DEFAULT_DOCUMENT])

    def prompt(self) -> bytes:
        payload: dict[str, Any] = {
            "request": "Perform the task with the given materials. Return the completed document in Markdown in the document field.",
            "agent_instructions": self.configuration,
            "instruction_precedence": list(self.configuration),
            "instruction.md": self.instruction,
            "prior_conversation": self.conversation,
            "materials": self.materials,
        }
        if self.deliverables != [DEFAULT_DOCUMENT]:
            payload["request"] = (
                "Perform the task using the supplied materials. Return one JSON object. "
                "Use each required filename exactly once as a key, with the complete UTF-8 document text as its value."
            )
            payload["deliverables"] = self.deliverables
        if self.task.get("tools") == "sandboxed":
            workspace.workspace_prompt(payload, self.deliverables)
        return canonical(payload)

    def plan(self) -> dict[str, Any]:
        def inventory(files: dict[str, str]) -> list[dict[str, Any]]:
            return [
                {
                    "file": name,
                    "bytes": len(data.encode()),
                    "sha256": digest(data.encode()),
                }
                for name, data in sorted(files.items())
            ]

        return {
            "role": "SUT",
            "agent": self.combo.harness,
            "harness": self.combo.harness,
            "harness_version": self.manifest["agent_version"],
            "requested_model": self.combo.model,
            "model_vendor": model_vendor(self.combo.model),
            "combo_sha256": self.combo.id,
            "snapshot_sha256": self.combo.snapshot_sha256,
            "provider": provider_for(self.adapter, self.runtime),
            "runtime": self.runtime,
            "config_sha256": self.manifest["config_sha256"],
            "effective_config_sha256": digest(
                canonical(
                    {
                        "harness": self.combo.harness,
                        "runtime": self.runtime,
                        "agent_version": self.manifest["agent_version"],
                        "contract": self.manifest["runner_contract"],
                        "instructions": list(self.configuration.items()),
                    }
                )
            ),
            "configuration_inventory_only": [
                {"scope": item["scope"], "path": item["path"]}
                for item in self.manifest["files"]
                if item["scope"] + "/" + item["path"] not in self.configuration
                and item["path"] not in getattr(self.adapter, "projected_files", set)()
            ],
            "task_files": inventory(
                {
                    "instruction.md": self.instruction,
                    **{"materials/" + n: v for n, v in self.materials.items()},
                }
            ),
            "prior_conversation": {
                "file": "p2b/context.json",
                "bytes": len(canonical(self.conversation)),
                "sha256": digest(canonical(self.conversation)),
            },
            "agent_instructions": inventory(self.configuration),
            "prompt_bytes": len(self.prompt()),
            "prompt_sha256": digest(self.prompt()),
            **(
                {"artifact": self.deliverables[0]}
                if len(self.deliverables) == 1
                else {}
            ),
            "deliverables": self.deliverables,
            "tool_policy": {
                "mode": "none",
                "tools": [],
                "writes": [],
                "network": False,
            },
        }


def load_inputs(task: Path, config: Path | Combo) -> Inputs:
    combo = config if isinstance(config, Combo) else Combo.from_snapshot(config)
    manifest = combo.manifest()
    adapter = get_harness(combo.harness)
    runtime = dict(manifest["runtime"])
    if combo.model != UNPINNED:
        runtime["model"] = combo.model
    task = task.resolve()
    instruction = safe_file(task, "instruction.md").read_text("utf-8-sig")
    root = safe_file(task, "environment/materials")
    materials = {
        p.relative_to(root).as_posix(): p.read_text("utf-8-sig")
        for p in plain_files(root)
    }
    settings = {}
    for item in adapter.instruction_files(manifest):
        name = item["path"]
        if item not in manifest["files"]:
            raise ValueError("Instruction outside the snapshot")
        if item["reference_only"]:
            raise ValueError(
                f"Cannot send a credential-bearing instruction file: {name}"
            )
        data = safe_file(combo.snapshot, "objects/" + item["sha256"]).read_bytes()
        if digest(data) != item["sha256"]:
            raise ValueError("Instruction changed since the snapshot")
        settings[item["scope"] + "/" + name] = (
            data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        )
    metadata = yaml.safe_load(safe_file(task, "p2b/task.yaml").read_text("utf-8"))
    conversation = json.loads(safe_file(task, "p2b/context.json").read_text("utf-8"))
    return Inputs(
        instruction,
        materials,
        conversation,
        settings,
        manifest,
        metadata,
        combo,
        runtime,
        adapter,
        read_deliverables(task),
    )


def failed(outcome: str, reason: str) -> dict[str, Any]:
    return {
        "outcome": outcome,
        "reason": reason,
        "criteria": [],
        "critical_failures": [],
    }


def _freeze_task(source: Path, frozen: Path) -> None:
    # Copy regular files, including rubric helpers and recorded judgments.
    # The verifier may also need genuinely empty material or evidence directories.
    pending = [(source, frozen)]
    while pending:
        path, target = pending.pop()
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError(f"Linked task member: {path.name}")
        if stat.S_ISDIR(info.st_mode):
            target.mkdir()
            pending.extend((child, target / child.name) for child in path.iterdir())
        elif stat.S_ISREG(info.st_mode):
            shutil.copyfile(path, target, follow_symlinks=False)
        else:
            raise ValueError(f"Expected a regular task member: {path.name}")

    def contents(directory: Path) -> dict[str, str]:
        return {
            p.relative_to(directory).as_posix(): file_digest(p)
            for p in regular_files(directory)
        }

    if contents(frozen) != contents(source):
        raise ValueError(
            "Task changed while preparing the batch; retry with a stable task pack"
        )


@dataclass
class Trial:
    folder: Path
    inputs: Inputs
    meta: dict[str, Any]
    start_clock: float
    verdict: dict[str, Any]


def run_batch(
    task: Path,
    config: Path,
    out: Path,
    count: int,
    timeout: float,
    budget: float,
    *,
    agent: AgentRunner | None = None,
    judge: Judge | None = None,
    plan_only: bool = False,
    trust_checks: bool = False,
    fake_judge: bool = False,
) -> dict[str, Any]:
    """Compatibility entry point for a single snapshot."""
    if not plan_only:
        require_trusted_checks(task, trust_checks)
    return run_combos(
        task,
        [Combo.from_snapshot(config)],
        out,
        count,
        timeout,
        budget,
        agent=agent,
        judge=judge,
        plan_only=plan_only,
        trust_checks=trust_checks,
        judge_spec="fake" if fake_judge else None,
    )


def run_combos(
    task: Path,
    combos: list[Combo],
    out: Path,
    count: int,
    timeout: float,
    budget: float,
    *,
    interleave: bool = False,
    judge_spec: str | None = None,
    judge_snapshot: Path | None = None,
    agent: AgentRunner | None = None,
    judge: Judge | None = None,
    plan_only: bool = False,
    trust_checks: bool = False,
) -> dict[str, Any]:
    if not combos or len({c.id for c in combos}) != len(combos):
        raise ValueError("Specify distinct combinations")
    if count <= 0 or not (0 < timeout < float("inf") and 0 < budget < float("inf")):
        raise ValueError(
            "Run count, timeout and batch budget must be positive and finite"
        )
    deadline = time.monotonic() + budget
    with (
        nullcontext(None)
        if plan_only
        else tempfile.TemporaryDirectory(prefix="p2b-frozen-")
    ) as host:
        if host is not None:
            frozen = Path(host) / "task"
            if frozen.resolve().is_relative_to(task.resolve()):
                raise ValueError(
                    "The temporary task directory must be outside the input task"
                )
            _freeze_task(task, frozen)
            require_trusted_checks(frozen, trust_checks)
            task = frozen
        validated = validate_pack(task, persist=False)
        if not validated["scoring_eligible"]:
            raise ValueError(
                "This task is not eligible for scoring. Attest and validate first."
            )
        cases = [load_inputs(task, c) for c in combos]
        subjects = tuple(c.model for c in combos)
        versions = {c.adapter.name: c.manifest["agent_version"] for c in cases}
        grader = judge or select_judge(
            task, judge_spec, subjects, snapshot=judge_snapshot, versions=versions
        )
        if isinstance(grader, HarnessJudge):
            grader.subjects = subjects
        plans = []
        for case in cases:
            plan = case.plan()
            plan["tool_policy"].update(
                timeout_seconds=timeout, batch_budget_seconds=budget
            )
            if case.task.get("tools") == "sandboxed":
                plan["tool_policy"] = workspace.policy(case.adapter, timeout, budget)
                plan["effective_config_sha256"] = digest(
                    canonical(
                        {
                            "document_profile": plan["effective_config_sha256"],
                            "workspace_policy": plan["tool_policy"],
                        }
                    )
                )
            plan["grading"] = planned_judging(task, grader)
            plans.append(plan)
        phase = "aa" if len(combos) == 1 else "ab"
        total = count * len(combos)
        if plan_only:
            if len(combos) == 1:
                return plans[0]
            return {
                "combos": plans,
                "phase": phase,
                "interleave": interleave,
                "requested_runs": total,
                "order": [
                    combos[index].id
                    for index, _ in schedule(len(combos), count, interleave)
                ],
            }
        if isinstance(grader, HarnessJudge) and plans[0]["grading"]["requests"]:
            grader.preflight()
        if agent is None:
            for case in cases:
                check_version(case.adapter, case.manifest["agent_version"])
                if not isinstance(case.adapter, DocumentHarness):
                    raise CapabilityUnavailable(
                        f"{case.adapter.name} cannot run document tasks"
                    )
        out.mkdir(parents=True, exist_ok=True)
        batch_id = uuid.uuid4().hex
        rows = []
        pending = []
        # Delay external judging until the actual model identities from every
        # SUT in this batch are known. Local replay has no external recipients.
        with tempfile.TemporaryDirectory(dir=out) as temp:
            for sequence, (index, repeat) in enumerate(
                schedule(len(cases), count, interleave), 1
            ):
                case = cases[index]
                runner = agent or DocumentRunner(
                    case.deliverables, harness=case.adapter
                )
                trial = _execute(case, runner, Path(temp), timeout, deadline)
                trial.meta.update(
                    batch_id=batch_id,
                    sequence=sequence,
                    trial=repeat,
                    phase=phase,
                    interleave=interleave,
                    timeout_seconds=timeout,
                    budget_seconds=budget,
                    rubric_revision=validated["revision_sha256"],
                    data_flow_plan=plans[index],
                    effective_config_sha256=plans[index]["effective_config_sha256"],
                )
                if isinstance(grader, HarnessJudge):
                    actual = trial.meta["actual_model"]
                    if (
                        case.combo.model != UNPINNED
                        and actual
                        and actual not in grader.subjects
                    ):
                        grader.subjects += (actual,)
                    pending.append(trial)
                else:
                    _grade(task, trial, grader, deadline)
                    rows.append(_publish(trial, out))
                if (
                    trial.verdict.get("reason") == "boundary_violation"
                    or time.monotonic() >= deadline
                ):
                    break
            for trial in pending:
                _grade(task, trial, grader, deadline)
            blocked = getattr(grader, "blocked_reason", None)
            for trial in pending:
                if blocked:
                    finalize_verdict(trial.verdict, blocked)
                rows.append(_publish(trial, out))
        return {"batch_id": batch_id, "requested_runs": total, "runs": rows}


def schedule(size: int, count: int, interleave: bool) -> Iterator[tuple[int, int]]:
    if interleave:
        for repeat in range(1, count + 1):
            for index in range(size):
                yield index, repeat
    else:
        for index in range(size):
            for repeat in range(1, count + 1):
                yield index, repeat


def _execute(
    case: Inputs, runner: AgentRunner, staging: Path, timeout: float, deadline: float
) -> Trial:
    run_id = uuid.uuid4().hex
    started = timestamp()
    start_clock = time.monotonic()
    folder = staging / run_id
    artifacts = folder / "artifacts"
    folder.mkdir()
    verdict: dict[str, Any] = {}
    policy_denials: list[dict[str, str]] = []
    invocation = None
    use_workspace = case.task.get("tools") == "sandboxed"
    log = folder / "tool-events.jsonl"
    with tempfile.TemporaryDirectory(prefix="p2b-run-") as private:
        temp = Path(private)
        work = temp / "work"
        work.mkdir()
        (work / "instruction.md").write_bytes(case.instruction.encode())
        for name, content in case.materials.items():
            path = safe_file(work, "materials/" + name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode())
        canary = temp / "boundary-canary"
        nonce = secrets.token_bytes(32)
        canary.write_bytes(nonce)
        remaining = min(timeout, deadline - time.monotonic())
        try:
            if remaining <= 0:
                raise TimeoutError
            if use_workspace:
                delivery = workspace.perform(
                    case.adapter,
                    case.prompt(),
                    work,
                    log,
                    remaining,
                    case.runtime,
                    case.deliverables,
                )
                invocation = delivery.invocation
                _save_delivery(artifacts, list(delivery.files), delivery.files)
            else:
                data = runner.deliver(case.prompt(), work, case.runtime, remaining)
                _save_delivery(artifacts, case.deliverables, data)
                invocation = getattr(runner, "last_invocation", None)
        except (TimeoutError, subprocess.TimeoutExpired):
            verdict = failed("timeout", "runner_timeout_or_budget")
        except (OSError, ValueError, RuntimeError) as exc:
            reason = getattr(exc, "kind", None) or str(exc)
            if isinstance(exc, ToolPolicyError):
                policy_denials = exc.denials
            verdict = failed(
                "infra_error",
                "boundary_violation" if reason == "tool_policy_violation" else reason,
            )
        artifacts.mkdir(exist_ok=True)
        intact = (
            canary.is_file()
            and not canary.is_symlink()
            and canary.read_bytes() == nonce
        )
        if not intact:
            verdict = failed("infra_error", "boundary_violation")
        if policy_denials:
            verdict["policy_denials"] = policy_denials
    actual = invocation.actual_model if invocation else None
    vendor = model_vendor(actual or case.combo.model)
    meta = {
        "run_id": run_id,
        "task_id": case.task["id"],
        "task_version": case.task["version"],
        "family": case.task["family"],
        "agent": case.adapter.name,
        "agent_version": case.manifest["agent_version"],
        "harness": case.adapter.name,
        "harness_version": case.manifest["agent_version"],
        "snapshot_manifest": case.manifest,
        "snapshot_sha256": case.combo.snapshot_sha256,
        "config_sha256": case.combo.snapshot_sha256,
        "combo_sha256": case.combo.id,
        "model": case.runtime.get("model", UNPINNED),
        "requested_model": case.combo.model,
        "actual_model": actual,
        "model_vendor": vendor,
        "actual_vendor": model_vendor(actual),
        "requested_vendor": model_vendor(case.combo.model),
        "usage": invocation.usage if invocation else None,
        "started_at": started,
        "sut_ended_at": timestamp(),
        "canary_intact": intact,
        "tools": case.task.get("tools", "none"),
        "tool_log": log.name if log.exists() else None,
    }
    return Trial(folder, case, meta, start_clock, verdict)


def _grade(task: Path, trial: Trial, grader: Judge, deadline: float) -> None:
    if trial.verdict:
        return
    try:
        if time.monotonic() >= deadline:
            raise TimeoutError
        trial.verdict = verify_task(
            task,
            trial.folder / "artifacts",
            grader,
            trust_checks=True,
            record_preflight_fault=True,
            deadline=deadline,
        )
    except TimeoutError:
        trial.verdict = failed("timeout", "batch_budget")
    except (OSError, ValueError, RuntimeError) as exc:
        trial.verdict = failed("infra_error", str(exc))


def _publish(trial: Trial, out: Path) -> dict[str, Any]:
    meta = trial.meta
    meta.update(
        ended_at=timestamp(),
        elapsed_seconds=round(time.monotonic() - trial.start_clock, 3),
    )
    TrialIdentity.model_validate(meta)
    json_file(trial.folder / "meta.json", meta)
    json_file(trial.folder / "verdict.json", trial.verdict)
    trial.folder.rename(out / meta["run_id"])
    return {
        "run_id": meta["run_id"],
        "combo_sha256": meta["combo_sha256"],
        "sequence": meta["sequence"],
        "outcome": trial.verdict["outcome"],
        "reason": trial.verdict.get("reason"),
        "canary_intact": meta["canary_intact"],
    }
