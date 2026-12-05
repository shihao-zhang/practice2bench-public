"""Measure which contrast samples exercise each side of a frozen criterion."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import AwareDatetime

from practice2bench.harness.vendors import model_vendor

from .models import Criterion, Digest, Identifier, Model
from .pack import read_criteria, read_task, validate_pack
from .samples import SAMPLES, SampleOrigins, read_origins, sample_digest
from .storage import bundled_path, digest, fingerprint, load_json, pack_lock, write_json
from .trust import check_files

COVERAGE = "p2b/boundary.json"
Side = Literal["inside", "outside"]


class Observation(Model):
    sample: Identifier
    task_id: Identifier
    task_revision: Digest
    scoring_revision: Digest
    artifact_sha256: Digest
    side: Side
    judge: str
    outcome: Literal["pass", "valid_fail", "undecidable", "infra_error", "timeout"]
    inside: list[Identifier]
    outside: list[Identifier]
    excluded: list[Identifier]
    needs_human_review: list[Identifier]


class BoundaryRecord(Model):
    format: Literal[1]
    calibrated_at: AwareDatetime
    inputs_sha256: Digest
    observations: list[Observation]


def _inputs(task: Path, frozen: dict[str, Any]) -> str:
    recordings = bundled_path(task, "p2b/fake-judge.json")
    items = bundled_path(task, SAMPLES)
    return fingerprint(
        {
            "revision": frozen["revision_sha256"],
            "samples": sample_digest(items) if items.is_dir() else None,
            "recordings": digest(recordings) if recordings.is_file() else None,
        }
    )


def _describe(criterion: Criterion, observations: list[Observation]) -> dict[str, Any]:
    cid = criterion.id
    inside = sorted(
        o.sample for o in observations if o.side == "inside" and cid in o.inside
    )
    outside = sorted(
        o.sample for o in observations if o.side == "outside" and cid in o.outside
    )
    if inside and outside:
        coverage = "both"
    elif inside:
        coverage = "inside_only"
    elif outside:
        coverage = "outside_only"
    else:
        coverage = "unobserved"
    return {
        "id": cid,
        "version": criterion.version,
        "inside": inside,
        "outside": outside,
        "coverage": coverage,
        "unexpected_rejections": sorted(
            o.sample for o in observations if o.side == "inside" and cid in o.outside
        ),
        "unresolved": sorted(o.sample for o in observations if cid in o.excluded),
        "needs_human_review": criterion.method == "judged" and not criterion.validated,
    }


def boundary_view(task: Path, frozen: dict[str, Any]) -> dict[str, Any]:
    """Build a reportable view without executing a check or invoking a judge."""
    path = bundled_path(task, COVERAGE)
    warnings = list(frozen["warnings"])
    record = BoundaryRecord.model_validate(load_json(path)) if path.is_file() else None
    if record and record.inputs_sha256 != _inputs(task, frozen):
        warnings.append("sample_calibration_stale")
        record = None
    elif record is None:
        warnings.append("samples_not_calibrated")
    obs = record.observations if record else []
    independents = set(frozen["samples"]["independent_alternatives"])
    tested = sorted(
        o.sample for o in obs if o.sample in independents and (o.inside or o.outside)
    )
    if not tested and "inside_not_independently_tested" not in warnings:
        warnings.append("inside_not_independently_tested")
    return {
        "calibrated_at": record.calibrated_at.isoformat() if record else None,
        "inputs_sha256": record.inputs_sha256 if record else None,
        "warnings": warnings,
        "independent_alternatives": tested,
        "judges": sorted({o.judge for o in obs}),
        "rejected_independent_alternatives": sorted(
            o.sample
            for o in obs
            if o.sample in independents and o.outcome == "valid_fail"
        ),
        "origins": frozen["samples"]["origins"],
        "observations": [
            o.model_dump(
                include={
                    "sample",
                    "task_id",
                    "task_revision",
                    "scoring_revision",
                    "artifact_sha256",
                    "side",
                    "outcome",
                    "judge",
                }
            )
            for o in obs
        ],
        "criteria": [_describe(c, obs) for c in read_criteria(task)],
        "unexpected_acceptances": sorted(
            o.sample for o in obs if o.side == "outside" and o.outcome == "pass"
        ),
        "unmeasured_samples": sorted(
            set(frozen["samples"]["origins"]["samples"]) - {o.sample for o in obs}
        ),
    }


@dataclass(frozen=True)
class Example:
    name: str
    side: Side
    task: Path
    artifacts: Path


def _meaning(criterion: Criterion) -> dict[str, Any]:
    return criterion.model_dump(
        include={
            "id",
            "version",
            "basis",
            "statement",
            "method",
            "check",
            "weight",
            "clarifiable",
        }
    )


def _examples(
    task: Path, origins: SampleOrigins, adjacent: Path | None, side: Side
) -> list[Example]:
    examples = []
    for name, source in sorted(origins.samples.items()):
        if source.kind == "adjacent":
            continue
        examples.append(
            Example(
                name,
                "outside" if source.kind == "should_fail" else "inside",
                task,
                bundled_path(task, f"{SAMPLES}/{name}"),
            )
        )
    if adjacent is not None:
        primary, variant = read_task(task), read_task(adjacent)
        if primary.family != variant.family or primary.id == variant.id:
            raise ValueError("Choose a distinct adjacent task in the same family")
        primary_rules = {c.id: _meaning(c) for c in read_criteria(task)}
        variant_rules = {c.id: _meaning(c) for c in read_criteria(adjacent)}
        if primary_rules != variant_rules:
            raise ValueError("Adjacent task has different criterion definitions")
        if check_files(task) != check_files(adjacent):
            raise ValueError("Adjacent task has different deterministic check files")
        kind = "should_pass" if side == "inside" else "should_fail"
        examples.append(
            Example(
                "adjacent", side, adjacent, bundled_path(adjacent, f"{SAMPLES}/{kind}")
            )
        )
    if not examples:
        raise ValueError("Provide sample documents to calibrate first")
    return examples


def _observed(
    example: Example, frozen: dict[str, Any], result: dict[str, Any], judge: str
) -> Observation:
    fields: dict[str, list[str]] = {
        "inside": [],
        "outside": [],
        "excluded": [],
        "needs_human_review": [],
    }
    for row in result["criteria"]:
        cid = row["id"]
        if row["needs_human_review"]:
            fields["needs_human_review"].append(cid)
        if row["status"] == "undecidable" or not row["scored"]:
            fields["excluded"].append(cid)
        elif (row["status"] == "met") != (row["weight"] < 0):
            fields["inside"].append(cid)
        else:
            fields["outside"].append(cid)
    return Observation(
        sample=example.name,
        task_id=frozen["id"],
        task_revision=frozen["revision_sha256"],
        scoring_revision=result["rubric_revision"],
        artifact_sha256=sample_digest(example.artifacts),
        judge=judge,
        side=example.side,
        outcome=result["outcome"],
        **fields,
    )


def calibrate(
    task: Path,
    *,
    judge: str | None = None,
    trust_checks: bool = False,
    adjacent: Path | None = None,
    side: Side = "inside",
    plan: bool = False,
) -> dict[str, Any]:
    """Exercise sample documents explicitly and store only derived evidence."""
    from practice2bench.verify.judge import select_judge
    from practice2bench.verify.service import verify_task

    from .trust import require_trusted_checks

    if side not in {"inside", "outside"}:
        raise ValueError("Expected inside or outside adjacent calibration")
    origins = read_origins(task)
    examples = _examples(task, origins, adjacent, side)
    packs = sorted({task, *(e.task for e in examples)})
    frozen = {p: validate_pack(p, persist=False) for p in packs}
    signatures = {p: _inputs(p, frozen[p]) for p in packs}
    models: set[str] = set()
    for p in packs:
        if not plan:
            require_trusted_checks(p, trust_checks)
        source = read_origins(p)
        models.update(source.author_models or ["unknown"])
        # A declared historical editor without a model identity cannot establish
        # the third-vendor constraint for a live judge.
        if source.author_vendors:
            known = {model_vendor(model) for model in source.author_models}
            if set(source.author_vendors) - known:
                models.add("unknown")
        models.update(s.model for s in source.samples.values() if s.model)
    judges = {p: select_judge(p, judge, tuple(sorted(models))) for p in packs}
    observations = []
    flows = {}
    sample_results = {}
    for example in examples:
        result = verify_task(
            example.task,
            example.artifacts,
            judges[example.task],
            plan=plan,
            trust_checks=trust_checks,
        )
        flows[example.name] = result if plan else result["data_flow_plan"]
        if not plan:
            sample_results[example.name] = {
                "outcome": result["outcome"],
                "critical_failures": result["critical_failures"],
            }
            observations.append(
                _observed(example, frozen[example.task], result, judge or "none")
            )
    if plan:
        return {"data_flow_plan": flows}
    with pack_lock(task):
        for p in packs:
            if signatures[p] != _inputs(p, validate_pack(p, persist=False)):
                raise ValueError("Sample or task changed during calibration; retry")
        record = BoundaryRecord(
            format=1,
            calibrated_at=datetime.now(UTC),
            inputs_sha256=signatures[task],
            observations=observations,
        )
        write_json(bundled_path(task, COVERAGE), record.model_dump(mode="json"))
    return {
        "data_flow_plan": flows,
        "sample_results": sample_results,
        **boundary_view(task, frozen[task]),
    }
