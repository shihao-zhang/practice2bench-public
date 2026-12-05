"""Harness inventory, snapshots and combinations."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from .combo import Combo
from .legacy import original_adapter
from .registry import get_harness, inventory
from .snapshot import load_manifest


def deprecated(old: str, replacement: str) -> None:
    print(f"Deprecated {old}. Use {replacement}.", file=sys.stderr)


class HarnessRequired(ValueError):
    kind = "harness_required"


def harness_name(args: argparse.Namespace) -> str:
    if args.agent:
        deprecated("--agent", "--harness")
        return str(args.agent)
    if not args.harness:
        raise HarnessRequired("Select a harness with --harness")
    return str(args.harness)


def selection(parser: argparse.ArgumentParser) -> None:
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--harness", help="harness identifier from 'p2b harness list'")
    flags.add_argument("--agent", help="deprecated alias for --harness")


def _snapshot(args: argparse.Namespace) -> dict[str, Any]:
    if args.legacy:
        deprecated("config " + args.operation, args.operation)
    if args.operation == "snapshot":
        harness = (
            original_adapter
            if args.legacy and not (args.harness or args.agent)
            else get_harness(harness_name(args))
        )
        return harness.snapshot(
            args.out, args.home or harness.default_home(), args.project, args.user_root
        )
    manifest = load_manifest(args.directory)
    harness = get_harness(manifest["agent"])
    return harness.restore(
        args.directory,
        args.home or harness.default_home(),
        args.project,
        args.user_root,
    )


def _create(args: argparse.Namespace) -> dict[str, Any]:
    value = Combo.from_snapshot(args.snapshot, harness=args.harness, model=args.model)
    return value.write(args.out)


def register(subparsers: Any) -> None:
    harness = subparsers.add_parser("harness", help="inspect harness capabilities")
    harness.add_subparsers(required=True).add_parser(
        "list", help="show installed versions and capabilities"
    ).set_defaults(handler=lambda _: inventory())
    legacy = subparsers.add_parser("config", help="deprecated snapshot commands")
    for group, is_legacy in (
        (subparsers, False),
        (legacy.add_subparsers(required=True), True),
    ):
        snap = group.add_parser("snapshot", help="inventory a harness snapshot")
        snap.add_argument("--out", type=Path, required=True)
        selection(snap)
        restore = group.add_parser(
            "restore", help="restore a harness snapshot to its selected roots"
        )
        restore.add_argument("directory", type=Path)
        for cmd, operation in ((snap, "snapshot"), (restore, "restore")):
            cmd.add_argument("--home", type=Path, help="harness settings directory")
            cmd.add_argument("--project", type=Path, default=Path.cwd())
            cmd.add_argument("--user-root", type=Path)
            cmd.set_defaults(handler=_snapshot, operation=operation, legacy=is_legacy)
    combo = subparsers.add_parser("combo", help="select a harness snapshot and model")
    create = combo.add_subparsers(required=True).add_parser(
        "create", help="write a combination reference"
    )
    create.add_argument("--harness", required=True)
    create.add_argument("--snapshot", type=Path, required=True)
    create.add_argument("--model", help="explicit model ID, defaults to unpinned")
    create.add_argument("--out", type=Path, required=True)
    create.set_defaults(handler=_create)
