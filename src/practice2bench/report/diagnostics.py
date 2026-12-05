"""Identify tasks that warrant review before drawing ability conclusions."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Any

from practice2bench.taskpack.review import local_resolution

if TYPE_CHECKING:
    from .core import Run

SUSPECT_NOTE = (
    "Heuristic: all valid runs across at least two combinations and two model vendors "
    "violated the same criterion. Review the material snapshot, accepted alternatives "
    "and clarifiable requirements. Shared failure can also reflect genuine difficulty."
)


def _violations(run: Run) -> set[str]:
    bad = set()
    for row in run.criteria:
        if row.get("scored") is False or row["status"] == "undecidable":
            continue
        if "violated" in row:
            failed = row["violated"] is True
        else:
            failed = (row["status"] == "unmet") != (row.get("weight", 1) < 0)
        if failed:
            bad.add(row["id"])
    return bad


def screen(runs: list[Run], requested: tuple[str, ...] = ()) -> dict[str, Any] | None:
    eligible = [r for r in runs if r.outcome in {"pass", "valid_fail"}]
    configs = {r.config for r in runs} | set(requested)
    if (
        len(configs) < 2
        or {r.config for r in eligible} != configs
        or any(r.outcome == "pass" for r in eligible)
    ):
        return None
    signatures = {
        (
            r.revision,
            r.version,
            tuple(sorted((row["id"], row["version"]) for row in r.criteria)),
        )
        for r in eligible
    }
    if len(signatures) != 1:
        return None
    vendors: dict[str, set[str]] = defaultdict(set)
    for r in eligible:
        vendor = r.info.get("model_vendor")
        if isinstance(vendor, str) and vendor.lower() not in {
            "",
            "unknown",
            "unpinned",
            "none",
            "default",
            "auto",
        }:
            vendors[r.config].add(vendor.lower())
    distinct = {v for subset in vendors.values() for v in subset}
    if len(distinct) < 2 or any(len(subset) > 1 for subset in vendors.values()):
        return None
    shared = set.intersection(*(_violations(r) for r in eligible))
    if not shared:
        return None
    result: dict[str, Any] = {
        "status": "suspect_task",
        "criteria": sorted(shared),
        "valid_runs": len(eligible),
        "combinations": sorted(configs),
        "vendors": sorted(distinct),
        "explanation": SUSPECT_NOTE,
    }
    task_revisions = {r.pack_revision for r in eligible}
    if len(task_revisions) == 1:
        revision = eligible[0].pack_revision
        if revision:
            resolution = local_resolution(eligible[0].task, revision)
            if (
                resolution
                and resolution.task_id == eligible[0].task
                and resolution.revision_sha256 == revision
                and max(r.ended_timestamp or r.timestamp for r in eligible)
                <= resolution.reviewed_at.timestamp()
            ):
                result.update(
                    status="reviewed", resolution=resolution.model_dump(mode="json")
                )
    return result


def coverage_records(runs: list[Run]) -> list[dict[str, Any]]:
    """Expose each distinct frozen coverage record without inferring one from another."""
    from practice2bench.taskpack.storage import fingerprint

    unique: dict[str, dict[str, Any]] = {}
    for run in runs:
        view = run.coverage
        if view:
            record = {"pack_revision": run.pack_revision, **view}
            unique[fingerprint(record)] = record
    return list(unique.values())


def diagnostic_lines(task: dict[str, Any]) -> list[tuple[str, str]]:
    lines: list[tuple[str, str]] = []
    if issue := task.get("review"):
        lines.append(("h3", "疑似题目问题 · Suspect task review"))
        if issue["status"] == "reviewed":
            decision = issue["resolution"]
            lines.append(
                ("p", f"专家已复核 · {decision['reviewed_at']} · {decision['note']}")
            )
        else:
            lines.append(
                (
                    "p",
                    f"启发式筛查 · {issue['valid_runs']} 次有效运行均违反 {', '.join(issue['criteria'])}。该题已移出能力分母，请复核材料、判据与可澄清项。",
                )
            )
    if views := task.get("boundary_coverage"):
        lines.append(("h3", "边界覆盖 · Boundary coverage"))
        names = {
            "both": "两侧均有",
            "inside_only": "仅圈内",
            "outside_only": "仅圈外",
            "unobserved": "尚无观测",
        }
        for view in views:
            if len(views) > 1:
                lines.append(("p", f"样本修订 · {view['inputs_sha256'] or '未校准'}"))
            if "inside_not_independently_tested" in view["warnings"]:
                lines.append(("p", "圈内未经独立检验。"))
            for name in view.get("independent_alternatives", []):
                source = view["origins"]["samples"][name]
                identity = source.get("model") or source["origin"]
                lines.append(("p", f"独立正例 · {name} · {identity}"))
            if judges := view.get("judges"):
                lines.append(("p", "校准所用 judge · " + ", ".join(judges)))
                if "fake" in judges:
                    lines.append(
                        ("p", "预录判定用于调试。judge 的可靠性需独立盲标验证。")
                    )
            if rejected := view.get("rejected_independent_alternatives"):
                lines.append(("p", "独立正例被拒绝，请复核 · " + ", ".join(rejected)))
            if "sample_calibration_stale" in view["warnings"]:
                lines.append(("p", "样本或判据已变更，请重新校准。"))
            if unmeasured := view.get("unmeasured_samples"):
                lines.append(("p", "尚未校准的对照 · " + ", ".join(unmeasured)))
            if view["unexpected_acceptances"]:
                lines.append(
                    (
                        "p",
                        "意外通过的反例 · " + ", ".join(view["unexpected_acceptances"]),
                    )
                )
            for row in view["criteria"]:
                inside = ", ".join(row["inside"]) or "无"
                outside = ", ".join(row["outside"]) or "无"
                text = f"{row['id']} · {names[row['coverage']]} · 圈内 {inside} · 圈外 {outside}"
                if row["needs_human_review"]:
                    text += " · 需人工复核"
                if row["unexpected_rejections"]:
                    text += " · 意外拒绝 " + ", ".join(row["unexpected_rejections"])
                if row["unresolved"]:
                    text += " · 无法判定 " + ", ".join(row["unresolved"])
                lines.append(("item", text))
    return lines
