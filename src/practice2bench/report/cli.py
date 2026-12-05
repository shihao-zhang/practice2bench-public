from __future__ import annotations

import argparse
import html
import re
from pathlib import Path
from typing import Any

from .core import build_report
from .diagnostics import diagnostic_lines


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = subparsers.add_parser(
        "report", help="Inspect runs and compare combinations"
    )
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument(
        "--aa", metavar="COMBO", help="Reference combination for repeated runs"
    )
    parser.add_argument("--ab", nargs="+", metavar="COMBO")
    parser.add_argument(
        "--baseline-runs",
        type=Path,
        action="append",
        metavar="DIR",
        help="Separate earlier A/A run directory (repeatable)",
    )
    parser.add_argument("--format", choices=("md", "html", "json"), default="md")
    parser.set_defaults(handler=handle)


def handle(args: argparse.Namespace) -> dict[str, Any] | str:
    ab = tuple(args.ab) if args.ab else None
    result = build_report(
        args.runs, aa=args.aa, ab=ab, baseline_roots=args.baseline_runs
    )
    return result if args.format == "json" or args.json else render(result, args.format)


def _record_line(name: str, counts: dict[str, int]) -> str:
    return (
        f"{name} — passed {counts['passed']}/{counts['eligible']} eligible, "
        f"{counts['runs']} runs, {counts['valid_fail']} valid failures, "
        f"{counts['timeout']} timeout, {counts['infra_error']} infrastructure error, "
        f"{counts['undecidable']} undecidable"
    )


def render(result: dict[str, Any], fmt: str) -> str:
    sections: list[tuple[str, str]] = [
        ("h1", "Model and harness regression report"),
        ("p", result["heuristic"]),
    ]
    labels = {
        "B better": "B 更好",
        "B worse": "B 更差",
        "inconclusive": "差异不足以判断",
    }
    for alert in result.get("alerts", []):
        sections.append(("p", f"{alert['reason']} — {alert['action']}"))
    for task in result["tasks"]:
        sections.append(("h2", task["id"]))
        sections.extend(diagnostic_lines(task))
        for cfg, counts in task["combinations"].items():
            sections.append(("item", _record_line(cfg, counts)))
        if aa := task["aa"]:
            early, late = aa["early"], aa["late"]
            sections.append(("h3", "A/A observations"))
            sections.append(
                (
                    "p",
                    f"{aa['config']} — early {early['passed']}/{early['eligible']}, "
                    f"late {late['passed']}/{late['eligible']}, observed spread "
                    + (aa["observed_spread"] or "unavailable"),
                )
            )
            sections.append(("p", "Baseline source — " + aa["source"] + "."))
        for ab in task["comparisons"]:
            sections.append(("h3", "A/B comparison"))
            sections.append(
                (
                    "p",
                    (
                        f"{ab['config_a']} → {ab['config_b']} — "
                        f"{ab['a']['passed']}/{ab['a']['eligible']} → "
                        f"{ab['b']['passed']}/{ab['b']['eligible']}. "
                        f"{labels[ab['conclusion']]} ({ab['conclusion']})."
                    ),
                )
            )
            if ab.get("p_value") is not None:
                sections.append(("p", f"Two-sided Fisher p = {ab['p_value']:.6g}."))
            reasons = {
                "same_effective_configuration": "有效设置相同，差异不足以归因。",
                "insufficient_samples": "样本不足。A/B 各需 5 次有效运行，A/A 至少 4 次。",
                "not_significant": "检验不显著。",
                "suspect_task": "该题待专家复核，已移出比较。",
                "within_aa_spread": "差异未超出 A/A 波动。",
            }
            if reason := reasons.get(ab.get("reason", "")):
                sections.append(("p", reason))
            if changes := ab.get("changes"):
                for key, values in changes["fields"].items():
                    sections.append(("item", f"{key} — {values['a']} → {values['b']}"))
                if files := changes["snapshot_files"]:
                    sections.append(
                        ("item", "Changed snapshot files — " + ", ".join(files))
                    )
                sections.append(("p", "Interpretation — " + changes["interpretation"]))
            if len(task["comparisons"]) > 1:
                ref = ab["reference"]
                sections.append(
                    (
                        "p",
                        f"Reference {ref['config']} — {ref['counts']['passed']}/{ref['counts']['eligible']} eligible, spread {ref['observed_spread'] or 'unavailable'}",
                    )
                )
        sections.append(("h3", "Critical failures"))
        if not task["critical_failures"]:
            sections.append(("p", "None recorded."))
        for failure in task["critical_failures"]:
            sections.append(
                ("item", f"{failure['run_id']} — {failure['criterion_id']}")
            )
        sections.append(("h3", "Run details"))
        for run in task["runs"]:
            title = f"{run['id']} · {run['config']} · task v{run['task_version']} · {run['outcome']}"
            if run["phase"] == "baseline":
                title += " · A/A baseline"
            sections.append(("h4", title))
            if info := run.get("combination"):
                sections.append(
                    (
                        "p",
                        (
                            f"Harness {info.get('harness')} {info.get('harness_version')} · "
                            f"requested {info.get('requested_model')} · actual {info.get('actual_model') or 'unreported'} · "
                            f"vendor {info.get('model_vendor') or 'unknown'} · {info.get('phase')} #{info.get('sequence')}"
                        ),
                    )
                )
            if run["reason"]:
                sections.append(("p", run["reason"]))
            for entry in run["criteria"]:
                review = (
                    " · human review required"
                    if entry.get("needs_human_review")
                    else ""
                )
                scored = (
                    " · excluded from scoring" if entry.get("scored") is False else ""
                )
                sections.append(
                    (
                        "item",
                        f"{entry['id']} v{entry['version']} — {entry['status']}{review}{scored}. "
                        + entry.get("reason", ""),
                    )
                )
    lines: list[str] = []
    if fmt == "html":
        lines.extend(
            [
                "<!doctype html>",
                '<html lang="en"><head><meta charset="utf-8">',
                "<title>Model and harness regression report</title></head><body><main>",
            ]
        )
    in_list = False
    for tag, value in sections:
        if fmt == "html":
            if tag == "item" and not in_list:
                lines.append("<ul>")
                in_list = True
            if tag != "item" and in_list:
                lines.append("</ul>")
                in_list = False
            node = "li" if tag == "item" else tag
            lines.append(f"<{node}>{html.escape(value)}</{node}>")
        else:
            # Run metadata, file names, and judge text are all untrusted prose.
            safe = re.sub(
                r"([\\`*_\[\]#|])",
                r"\\\1",
                html.escape(" ".join(value.splitlines()), quote=False),
            )
            if lines and (tag != "item" or not in_list):
                lines.append("")
            prefix = (
                "-"
                if tag == "item"
                else "#" * int(tag[1])
                if tag.startswith("h")
                else ""
            )
            lines.append((prefix + " " if prefix else "") + safe)
            in_list = tag == "item"
    if fmt == "html":
        if in_list:
            lines.append("</ul>")
        lines.append("</main></body></html>")
    return "\n".join(lines)
