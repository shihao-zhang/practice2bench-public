from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from itertools import combinations
from pathlib import Path
from typing import Any

from .diagnostics import coverage_records, screen
from .statistics import comparison_decision

OUTCOMES = ("pass", "valid_fail", "timeout", "infra_error", "undecidable")
HEURISTIC = (
    "An A/B direction requires at least 5 eligible observations per group, "
    "4 eligible A/A observations, and a two-sided Fisher p-value ≤ 0.05. "
    "The absolute difference must also exceed the spread between the chronological "
    "A/A halves (a descriptive heuristic)."
)


@dataclass
class Run:
    id: str
    task: str
    config: str
    effective_config: str | None
    timestamp: float
    version: int
    revision: str | None
    outcome: str
    reason: str
    criteria: list[dict[str, Any]]
    critical: list[str]
    info: dict[str, Any]
    judge_blocked: str | None
    excluded: bool = False
    pack_revision: str | None = None
    ended_timestamp: float | None = None
    coverage: dict[str, Any] | None = None

    @classmethod
    def load(cls, directory: Path) -> Run:
        try:
            meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
            verdict = json.loads(
                (directory / "verdict.json").read_text(encoding="utf-8")
            )
            task = meta["task_id"]
            if verdict.get("task_id", task) != task:
                raise ValueError("verdict task does not match metadata")
            outcome = verdict["outcome"]
            if outcome not in OUTCOMES:
                raise ValueError("unknown outcome " + str(outcome))
            rows = verdict.get("criteria", [])
            if not isinstance(rows, list) or not all(
                isinstance(row, dict)
                and isinstance(row.get("id"), str)
                and type(row.get("version")) is int
                and row["version"] >= 1
                and row.get("status") in {"met", "unmet", "undecidable"}
                for row in rows
            ):
                raise ValueError("invalid criterion results")
            revision = verdict.get("rubric_revision")
            if outcome in {"pass", "valid_fail"} and (
                not isinstance(revision, str)
                or not revision
                or not rows
                or verdict.get("scoring_eligible") is False
            ):
                raise ValueError(
                    "scored run requires eligible, versioned criterion results"
                )
            critical = verdict.get("critical_failures", [])
            if not isinstance(critical, list) or not all(
                isinstance(item, str) for item in critical
            ):
                raise ValueError("invalid critical failures")
            timestamp = datetime.fromisoformat(meta["started_at"])
            if timestamp.tzinfo is None:
                raise ValueError("started_at needs a UTC offset")
            detail = verdict.get("reason") or ", ".join(
                str(err["reason"]) for err in verdict.get("errors", [])
            )
            info = {
                k: meta[k]
                for k in (
                    "combo_sha256",
                    "snapshot_sha256",
                    "harness",
                    "harness_version",
                    "model_vendor",
                    "requested_model",
                    "actual_model",
                    "sequence",
                    "trial",
                    "batch_id",
                    "phase",
                )
                if k in meta
            }
            end = datetime.fromisoformat(meta.get("ended_at") or meta["started_at"])
            if end.tzinfo is None:
                raise ValueError("ended_at needs a UTC offset")
            if "snapshot_manifest" in meta:
                info["snapshot_files"] = {
                    f["scope"] + "/" + f["path"]: f["sha256"]
                    for f in meta["snapshot_manifest"]["files"]
                }
            flow = verdict.get("data_flow_plan") or meta.get("data_flow_plan", {}).get(
                "grading", {}
            )
            return cls(
                id=meta.get("run_id", directory.name),
                task=task,
                config=meta.get("combo_sha256") or meta["config_sha256"],
                info=info,
                coverage=meta.get("boundary_coverage"),
                pack_revision=meta.get("rubric_revision", revision),
                ended_timestamp=end.timestamp(),
                judge_blocked=flow.get("blocked_reason")
                if flow.get("withheld_criteria") or flow.get("requests")
                else None,
                effective_config=meta.get("effective_config_sha256"),
                timestamp=timestamp.timestamp(),
                version=verdict.get("task_version", meta["task_version"]),
                revision=revision,
                outcome=outcome,
                reason=detail,
                criteria=rows,
                critical=critical,
            )
        except (KeyError, AttributeError, TypeError, ValueError, OSError) as exc:
            raise ValueError(f"Invalid run in {directory}: {exc}") from exc


def read_runs(roots: list[Path]) -> list[Run]:
    directories: set[Path] = set()
    for root in roots:
        if not root.is_dir():
            raise ValueError(f"Missing runs directory: {root}")
        if (root / "meta.json").exists() or (root / "verdict.json").exists():
            directories.add(root.resolve())
            continue
        found = {
            file.parent.resolve()
            for name in ("meta.json", "verdict.json")
            for file in root.rglob(name)
            if "artifacts" not in file.relative_to(root).parts[:-1]
        }
        if not found:
            raise ValueError(f"No run records in {root}")
        directories.update(found)
    records = sorted(
        (Run.load(p) for p in directories), key=lambda r: (r.task, r.timestamp, r.id)
    )
    if len({r.id for r in records}) != len(records):
        raise ValueError("Duplicate run_id across inputs")
    return records


def _counts(runs: list[Run]) -> dict[str, int]:
    outcomes = Counter(r.outcome for r in runs)
    excluded = sum(r.excluded and r.outcome in {"pass", "valid_fail"} for r in runs)
    return {
        "passed": outcomes["pass"],
        "eligible": outcomes["pass"] + outcomes["valid_fail"] - excluded,
        "excluded_suspect_task": excluded,
        "runs": len(runs),
        **{outcome: outcomes[outcome] for outcome in OUTCOMES},
    }


def _ratio(counts: dict[str, int]) -> Fraction:
    return Fraction(counts["passed"], counts["eligible"])


def _fraction(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


def _comparable(runs: list[Run]) -> None:
    versions = {
        (
            r.version,
            r.revision,
            tuple(sorted((row["id"], row["version"]) for row in r.criteria)),
        )
        for r in runs
        if r.revision and r.criteria
    }
    if len(versions) > 1 or len({r.version for r in runs}) > 1:
        raise ValueError(
            "Task or criterion versions differ. Re-score the original artifacts with the "
            "same new rubric before comparing. Separate baselines if the task meaning changed."
        )


def _aa(runs: list[Run], config: str) -> dict[str, Any]:
    pool = [r for r in runs if r.config == config]
    _comparable(pool)
    eligible = [
        r for r in pool if r.outcome in {"pass", "valid_fail"} and not r.excluded
    ]
    middle = len(eligible) // 2
    early, late = _counts(eligible[:middle]), _counts(eligible[middle:])
    noise = abs(_ratio(early) - _ratio(late)) if middle else None
    return {
        "config": config,
        "counts": _counts(pool),
        "early": early,
        "late": late,
        "observed_spread": _fraction(noise) if noise is not None else None,
    }


def _differences(left: list[Run], right: list[Run]) -> dict[str, Any]:
    if not left or not right or not left[0].info or not right[0].info:
        return {}
    a, b = left[0].info, right[0].info
    fields = {}
    for name in ("harness", "harness_version", "requested_model", "snapshot_sha256"):
        if a.get(name) != b.get(name):
            fields[name] = {"a": a.get(name), "b": b.get(name)}
    files_a = a.get("snapshot_files", {})
    files_b = b.get("snapshot_files", {})
    changed = [
        name
        for name in sorted(files_a.keys() | files_b.keys())
        if files_a.get(name) != files_b.get(name)
    ]
    return {
        "fields": fields,
        "snapshot_files": changed,
        "interpretation": "whole combination"
        if len(fields) > 1
        else "single recorded change",
    }


def build_report(
    roots: list[Path],
    *,
    aa: str | None = None,
    ab: tuple[str, ...] | None = None,
    baseline_roots: list[Path] | None = None,
) -> dict[str, Any]:
    measured = read_runs(roots)
    historical = read_runs(baseline_roots) if baseline_roots else []
    if historical and not (aa or ab):
        raise ValueError("Choose the baseline combination with --aa or --ab")
    historical_ids = {r.id for r in historical}
    if any(r.id in historical_ids for r in measured):
        raise ValueError("A/A baseline and comparison must contain separate runs")
    records = sorted(
        [*historical, *measured], key=lambda r: (r.task, r.timestamp, r.id)
    )
    configs = {r.config for r in records}

    def resolve(alias: str) -> str:
        if alias in configs:
            return alias
        matches = {r.config for r in records if r.info.get("snapshot_sha256") == alias}
        if len(matches) > 1:
            raise ValueError(
                "Snapshot belongs to several combinations, supply combo_sha256"
            )
        return next(iter(matches), alias)

    aa = resolve(aa) if aa else None
    if ab:
        ab = tuple(resolve(name) for name in ab)
    elif (
        not aa and len(configs) > 1 and all("combo_sha256" in r.info for r in measured)
    ):
        ab = tuple(dict.fromkeys(r.config for r in measured))
    selected = set(ab or ()) | ({aa} if aa else set())
    if selected - configs:
        raise ValueError(
            "Unknown combination: " + ", ".join(sorted(selected - configs))
        )
    if ab and (len(ab) < 2 or len(set(ab)) != len(ab)):
        raise ValueError("A/B needs at least two distinct combinations")
    tasks: list[dict[str, Any]] = []
    for task_id in sorted({r.task for r in records}):
        runs = [r for r in records if r.task == task_id]
        issue = screen(runs, tuple(ab or ()))
        suspect = bool(issue and issue["status"] == "suspect_task")
        if suspect:
            for run in runs:
                run.excluded = True
        pools = {
            cfg: [r for r in runs if r.config == cfg]
            for cfg in sorted({r.config for r in runs})
        }
        # Counts from different rubric versions are not pooled for any combination.
        for pool in pools.values():
            _comparable(pool)
            if len({r.effective_config for r in pool if r.effective_config}) > 1:
                raise ValueError(
                    "One combination produced different effective settings"
                )
        baseline = aa or (ab[0] if ab else None)
        reference_runs = (
            [r for r in runs if r.id in historical_ids] if historical else runs
        )

        def reference(
            target: str, reference_runs: list[Run] = reference_runs
        ) -> dict[str, Any]:
            ref = _aa(reference_runs, target)
            ref["source"] = (
                "separate earlier runs"
                if historical
                else "repeated runs in the supplied set"
            )
            ref["run_ids"] = [r.id for r in reference_runs if r.config == target]
            return ref

        ref = reference(baseline) if baseline else None
        comparisons = []
        for pair in combinations(ab or (), 2):
            reference_id = aa or pair[0]
            pair_ref = reference(reference_id)
            _comparable([r for r in runs if r.config in {*pair, reference_id}])
            compared = [
                r for r in runs if r.id not in historical_ids and r.config in pair
            ]
            earlier = [r.timestamp for r in reference_runs if r.config == reference_id]
            if (
                historical
                and earlier
                and compared
                and max(earlier) >= min(r.timestamp for r in compared)
            ):
                raise ValueError(
                    "The separate A/A baseline must precede the A/B observations"
                )
            a, b = (_counts([r for r in compared if r.config == cfg]) for cfg in pair)
            difference = (
                _ratio(b) - _ratio(a) if a["eligible"] and b["eligible"] else None
            )
            effective = {r.effective_config for r in compared}
            identical = (
                len({r.config for r in compared}) == 2
                and len(effective) == 1
                and None not in effective
            )
            comparison = {
                "config_a": pair[0],
                "config_b": pair[1],
                "a": a,
                "b": b,
                "difference": _fraction(difference) if difference is not None else None,
                **comparison_decision(a, b, pair_ref, identical),
                "attribution": "same_effective_configuration" if identical else None,
            }
            comparison["reference"] = pair_ref
            if suspect:
                comparison["reason"] = "suspect_task"
            comparison["changes"] = _differences(
                pools.get(pair[0], []), pools.get(pair[1], [])
            )
            comparisons.append(comparison)
        counts_by_combo = {cfg: _counts(pool) for cfg, pool in pools.items()}
        tasks.append(
            {
                "id": task_id,
                "suspect_task": suspect,
                "review": issue,
                "boundary_coverage": coverage_records(runs),
                "combinations": counts_by_combo,
                "configurations": counts_by_combo,
                "aa": ref,
                "ab": comparisons[0] if len(comparisons) == 1 else None,
                "comparisons": comparisons,
                "critical_failures": [
                    {"run_id": r.id, "criterion_id": criterion}
                    for r in runs
                    for criterion in r.critical
                ],
                "runs": [
                    {
                        "id": r.id,
                        "combination": {
                            k: v for k, v in r.info.items() if k != "snapshot_files"
                        },
                        "judge_blocked": r.judge_blocked,
                        "phase": "baseline" if r.id in historical_ids else "observed",
                        "config": r.config,
                        "effective_config_sha256": r.effective_config,
                        "task_version": r.version,
                        "rubric_revision": r.revision,
                        "outcome": r.outcome,
                        "excluded_suspect_task": r.excluded,
                        "reason": r.reason,
                        "criteria": [
                            {
                                k: row[k]
                                for k in (
                                    "id",
                                    "version",
                                    "status",
                                    "reason",
                                    "needs_human_review",
                                    "violated",
                                    "scored",
                                )
                                if k in row
                            }
                            for row in r.criteria
                        ],
                    }
                    for r in runs
                ],
            }
        )
    alerts = []
    for reason in sorted({r.judge_blocked for r in records if r.judge_blocked}):
        alerts.append(
            {
                "reason": reason,
                "runs": [r.id for r in records if r.judge_blocked == reason],
                "action": "Choose a judge from a different model vendor."
                if reason == "judge_vendor_conflict"
                else "Pin the SUT and judge model IDs and identify their vendors.",
            }
        )
    if ab and len(ab) > 2:
        alerts.append(
            {
                "reason": "multiple_comparisons",
                "action": "More pairs increase the chance of observing differences by chance.",
            }
        )
    return {
        "heuristic": HEURISTIC,
        "alerts": alerts,
        "tasks": tasks,
        "suspect_tasks": [
            {"task_id": task["id"], **task["review"]}
            for task in tasks
            if task["suspect_task"]
        ],
    }
