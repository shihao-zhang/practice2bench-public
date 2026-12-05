from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from practice2bench.harness.combo import Combo
from practice2bench.harness.vendors import UNPINNED

from .judge import select_judge
from .service import verify_task


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = subparsers.add_parser(
        "verify", help="Score an artifact using a frozen task pack"
    )
    parser.add_argument("task", type=Path)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument(
        "--judge",
        metavar="HARNESS:MODEL|fake",
        help="independent judge or local replay",
    )
    parser.add_argument(
        "--judge-snapshot", type=Path, help="pin the judge's harness version"
    )
    parser.add_argument(
        "--combo",
        type=Path,
        action="append",
        default=[],
        help="subject provenance (repeat for all compared combos)",
    )
    parser.add_argument(
        "--plan", action="store_true", help="List judge transfers without scoring"
    )
    parser.add_argument(
        "--trust-checks",
        action="store_true",
        help="Allow this external pack's Python checks to execute with your user permissions",
    )
    parser.set_defaults(handler=handle)


def handle(args: argparse.Namespace) -> dict[str, Any]:
    combos = [Combo.load(p) for p in args.combo]
    models = [c.model for c in combos]
    versions = {c.harness: c.manifest()["agent_version"] for c in combos}
    meta = args.artifacts.parent / "meta.json"
    if args.artifacts.name == "artifacts" and meta.is_file():
        stored = json.loads(meta.read_bytes())
        requested = stored.get("requested_model") or UNPINNED
        models.append(requested)
        harness = stored.get("harness") or stored.get("agent")
        version = stored.get("harness_version") or stored.get("agent_version")
        if harness and version:
            versions.setdefault(harness, version)
        if requested != UNPINNED and stored.get("actual_model"):
            models.append(stored["actual_model"])
    judge = select_judge(
        args.task,
        args.judge,
        tuple(models),
        snapshot=args.judge_snapshot,
        versions=versions,
    )
    return verify_task(
        args.task, args.artifacts, judge, plan=args.plan, trust_checks=args.trust_checks
    )
