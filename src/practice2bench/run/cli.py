"""Run document tasks and retain evidence."""

import argparse
from pathlib import Path
from typing import Any

from practice2bench.harness.cli import deprecated
from practice2bench.harness.combo import Combo

from .service import run_combos


def _run(args: argparse.Namespace) -> dict[str, Any]:
    if args.agent:
        deprecated("--agent", "--combo")
    if args.config:
        deprecated("--config", "--combo")
        combos = [Combo.from_snapshot(args.config, harness=args.agent)]
    else:
        combos = [Combo.load(p) for p in args.combo]
        if args.agent and any(c.harness != args.agent for c in combos):
            raise ValueError("The legacy harness flag differs from the combination")
    return run_combos(
        args.task,
        combos,
        args.out,
        args.runs,
        args.timeout,
        args.budget,
        interleave=args.interleave,
        judge_spec=args.judge,
        judge_snapshot=args.judge_snapshot,
        plan_only=args.plan,
        trust_checks=args.trust_checks,
    )


def register(subparsers: Any) -> None:
    run = subparsers.add_parser(
        "run", help="run combinations on a task and retain evidence"
    )
    run.add_argument("task", type=Path)
    run.add_argument("--agent", help="deprecated harness identifier")
    group = run.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--combo", type=Path, action="append", help="repeat for multiple combinations"
    )
    group.add_argument("--config", type=Path, help="deprecated harness snapshot input")
    run.add_argument(
        "--interleave",
        action="store_true",
        help="alternate combinations on every trial",
    )
    run.add_argument(
        "--runs", type=int, default=1, help="number of trials per combination"
    )
    run.add_argument(
        "--timeout", type=float, default=120, help="wall seconds per SUT call"
    )
    run.add_argument(
        "--budget", type=float, default=600, help="wall seconds for the complete batch"
    )
    run.add_argument("--out", type=Path, default=Path("runs"))
    run.add_argument(
        "--plan",
        action="store_true",
        help="show inputs and recipients without execution",
    )
    run.add_argument("--judge", metavar="HARNESS:MODEL|fake")
    run.add_argument(
        "--judge-snapshot", type=Path, help="pin the judge's harness version"
    )
    run.add_argument(
        "--trust-checks",
        action="store_true",
        help="Allow this external pack's Python checks to execute with your user permissions",
    )
    run.set_defaults(handler=_run)
