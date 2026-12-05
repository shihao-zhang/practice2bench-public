"""Prepare the blind data flow once and use it unchanged during verification."""

from __future__ import annotations

import hashlib
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from practice2bench.taskpack.deliverables import read_deliverables
from practice2bench.taskpack.models import Criterion
from practice2bench.taskpack.pack import read_criteria, validate_pack
from practice2bench.taskpack.trust import require_trusted_checks

from .judge import (
    CheckResult,
    FakeJudge,
    HarnessJudge,
    Judge,
    JudgeFailure,
    JudgeInput,
    UnselectedJudge,
    encoded,
    parse_response,
    read_artifacts,
    regular_files,
    transfer_plan,
)


def _revision(task: Path, frozen: str, criteria: list[Criterion], judge: Judge) -> str:
    # The pack freezes required checks. Include any shared helper modules and
    # the actual judge definition as partners can choose different implementations.
    files = [task / "p2b/context.json"]
    checks = task / "p2b" / "checks"
    if checks.exists():
        files.extend(p for p in regular_files(checks) if "__pycache__" not in p.parts)
    digests = {
        p.relative_to(task).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in files
    }
    definition = {
        "protocol": 1,
        "frozen_pack": frozen,
        "deliverables": read_deliverables(task),
        "files": digests,
        "judge": [
            judge.name,
            judge.service,
            getattr(judge, "model", None),
            getattr(judge, "prepared_version", None)
            or getattr(judge, "expected_version", None),
            getattr(judge, "runtime", None),
            judge.recordings if isinstance(judge, FakeJudge) else None,
        ]
        if any(c.method == "judged" for c in criteria)
        else None,
    }
    return hashlib.sha256(encoded(definition)).hexdigest()


def _evidence(criterion: Criterion, artifacts: dict[str, str]) -> JudgeInput:
    anchor = criterion.source_anchor
    context = criterion.model_dump(
        mode="json", include={"id", "statement", "basis", "weight", "clarifiable"}
    )
    materials = {anchor.file: anchor.quote} if anchor else {}
    return JudgeInput(context, artifacts, materials)


def planned_judging(
    task: Path, judge: Judge, artifact_name: str | None = None
) -> dict[str, Any]:
    """Describe the grading destination before the runner has an artifact."""
    validate_pack(task, persist=False)
    filenames = (
        [artifact_name] if artifact_name is not None else read_deliverables(task)
    )
    requests = []
    for criterion in read_criteria(task):
        if criterion.method != "judged":
            continue
        static = _evidence(criterion, {}).manifest()
        row = {
            key: static[key]
            for key in (
                "criterion_id",
                "criterion_bytes",
                "criterion_fields",
                "materials",
            )
        }
        row["artifacts"] = [
            {
                "file": filename,
                "scope": "entire UTF-8 artifact",
                "bytes": None,
                "sha256": None,
                "available": "after SUT execution",
            }
            for filename in filenames
        ]
        requests.append(row)
    return transfer_plan(judge, requests)


def _check(
    task: Path, artifacts: Path, reference: str | None, timeout: float
) -> tuple[CheckResult, str]:
    if not reference:
        raise JudgeFailure("missing_check")
    filename, sep, name = reference.partition(":")
    checks = (task / "p2b" / "checks").resolve()
    path = (checks / filename).resolve()
    if not sep or not path.is_relative_to(checks) or not path.is_file():
        raise JudgeFailure("invalid_check")
    cmd = [
        sys.executable,
        str(Path(__file__).with_name("check_worker.py")),
        str(path),
        name,
        str(artifacts.resolve()),
        str((task / "environment" / "materials").resolve()),
    ]
    try:
        run = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise JudgeFailure("check_timeout") from exc
    except OSError as exc:
        raise JudgeFailure("check_unavailable") from exc
    if run.returncode:
        raise JudgeFailure("check_error")
    return parse_response(run.stdout.decode("utf-8", errors="replace")), ""


def verify_task(
    task: Path,
    artifacts: Path,
    judge: Judge | None = None,
    *,
    plan: bool = False,
    deadline: float | None = None,
    trust_checks: bool = False,
    record_preflight_fault: bool = False,
) -> dict[str, Any]:
    if not plan:
        require_trusted_checks(task, trust_checks)
    judge = UnselectedJudge() if judge is None else judge
    summary = validate_pack(task, persist=False)
    criteria = read_criteria(task)
    if not artifacts.is_dir():
        raise ValueError("artifact directory does not exist")
    judged = [criterion for criterion in criteria if criterion.method == "judged"]
    if judged:
        texts = read_artifacts(artifacts)
    else:
        regular_files(artifacts)
        texts = {}
    evidence = {c.id: _evidence(c, texts) for c in judged}
    flow = transfer_plan(judge, [item.manifest() for item in evidence.values()])
    if plan:
        return flow

    fault = None
    if flow["requests"] and isinstance(judge, HarnessJudge):
        try:
            judge.ensure_version()
        except (OSError, ValueError, RuntimeError) as exc:
            if not record_preflight_fault:
                raise
            # Preserve checks on a completed SUT if the judge changes mid-batch.
            fault = getattr(exc, "kind", "judge_version_probe_failed")
            flow["preflight_error"] = fault

    # A non-eligible sample can still be inspected and debugged. The resulting
    # run is ineligible for an ability score, regardless of individual checks.
    revision = _revision(task, summary["revision_sha256"], criteria, judge)
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    sent = []
    for criterion in criteria:
        remaining = deadline - time.monotonic() if deadline is not None else 30.0
        if remaining <= 0:
            raise TimeoutError("batch_budget")
        raw = ""
        try:
            if criterion.method == "judged":
                if fault:
                    raise JudgeFailure(fault)
                if blocked := getattr(judge, "blocked_reason", None):
                    result = CheckResult(status="undecidable", reason=blocked)
                else:
                    if deadline is not None and isinstance(judge, HarnessJudge):
                        judge.timeout = min(judge.timeout, remaining)
                    sent.append(evidence[criterion.id].manifest())
                    raw = judge.assess(evidence[criterion.id])
                    result = parse_response(raw)
            else:
                result, raw = _check(
                    task, artifacts, criterion.check, min(remaining, 30.0)
                )
        except JudgeFailure as exc:
            errors.append({"id": criterion.id, "reason": exc.kind})
            raw = exc.raw
            result = CheckResult(status="undecidable", reason=exc.kind)
        except (TimeoutError, OSError) as exc:
            kind = "timeout" if isinstance(exc, TimeoutError) else "unavailable"
            errors.append({"id": criterion.id, "reason": kind})
            result = CheckResult(status="undecidable", reason=kind)
        review = criterion.method == "judged" and not criterion.validated
        negative = criterion.weight < 0
        triggered = negative and result.status == "met"
        missed = not negative and result.status == "unmet" and not criterion.clarifiable
        # Requirements identified only after reveal must be supported at t0.
        grounded = (
            not criterion.drafted_after_reveal
            or criterion.basis_available_at_t0 == "yes"
        )
        violated = grounded and (triggered or missed)
        rows.append(
            {
                "id": criterion.id,
                "version": criterion.version,
                "status": result.status,
                "reason": result.reason,
                "method": criterion.method,
                "basis": criterion.basis,
                "weight": criterion.weight,
                "needs_human_review": review,
                "raw_response": raw,
                "violated": violated,
                "scored": grounded,
            }
        )
    flow["requests"] = sent
    if deadline is not None and time.monotonic() >= deadline:
        raise TimeoutError("batch_budget")
    verdict = {
        "task_id": summary["id"],
        "task_version": summary["version"],
        "rubric_revision": revision,
        "scoring_eligible": summary["scoring_eligible"],
        "errors": errors,
        "criteria": rows,
        "data_flow_plan": flow,
        "judge_harness_version": getattr(judge, "prepared_version", None),
        "judge_actual_models": list(judge.actual_models)
        if isinstance(judge, HarnessJudge)
        else [],
    }
    finalize_verdict(verdict, getattr(judge, "blocked_reason", None))
    return verdict


def finalize_verdict(verdict: dict[str, Any], blocked: str | None = None) -> None:
    """Apply the final vendor check, then derive all aggregates from criterion rows."""
    rows = verdict["criteria"]
    if not rows:
        return  # Runner errors and timeouts carry no criterion evidence.
    if blocked:
        for row in rows:
            if row["method"] == "judged":
                verdict["data_flow_plan"]["blocked_reason"] = blocked
                row.update(
                    status="undecidable",
                    reason=blocked,
                    violated=False,
                    needs_human_review=True,
                )
    errors = verdict["errors"]
    eligible = verdict["scoring_eligible"]
    fault_ids = {err["id"] for err in errors}
    checks = [row for row in rows if row["method"] == "deterministic"]
    check_fault = any(row["id"] in fault_ids for row in checks)
    hard_failure = any(
        row["violated"] and row["basis"] == "hard_constraint" for row in checks
    )
    violations = [row for row in rows if row["violated"]]
    scored = [row for row in rows if row["scored"]]
    verdict["critical_failures"] = [
        row["id"]
        for row in violations
        if row["basis"] == "hard_constraint" or row["weight"] < 0
    ]
    verdict["judge_faults"] = [
        {"id": row["id"], "reason": row["reason"]}
        for row in rows
        if row["method"] == "judged" and row["status"] == "undecidable"
    ]
    if eligible and hard_failure and not check_fault:
        outcome = "valid_fail"
    elif errors:
        outcome = "infra_error"
    elif (
        not eligible
        or not scored
        or any(row["status"] == "undecidable" for row in scored)
    ):
        outcome = "undecidable"
    elif violations:
        outcome = "valid_fail"
    else:
        outcome = "pass"
    verdict["outcome"] = outcome
