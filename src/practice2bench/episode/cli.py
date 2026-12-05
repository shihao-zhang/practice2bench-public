from __future__ import annotations

import argparse
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from pydantic import ValidationError

from practice2bench.harness.base import CapabilityUnavailable, TraceImporter
from practice2bench.harness.cli import harness_name, selection
from practice2bench.harness.registry import get_harness

from .models import Episode


def parse_episode(data: bytes) -> Episode:
    try:
        return Episode.model_validate_json(data)
    except ValidationError as error:
        location = ".".join(map(str, error.errors(include_input=False)[0]["loc"]))
        raise ValueError(f"invalid episode at {location or 'root'}") from None


def import_session(args: argparse.Namespace) -> dict[str, Any]:
    source, out = Path(args.session_file), Path(args.out)
    if source.resolve() == out.resolve():
        raise ValueError("output must differ from the session file")
    harness = get_harness(harness_name(args))
    if not isinstance(harness, TraceImporter):
        raise CapabilityUnavailable(f"{harness.name} cannot import traces")
    episode = harness.import_trace(source)
    out.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=out.parent, delete=False) as stream:
        tmp = Path(stream.name)
    try:
        tmp.write_bytes((episode.model_dump_json(indent=2) + "\n").encode("utf-8"))
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    return episode.summary()


def show(args: argparse.Namespace) -> dict[str, str | int]:
    return parse_episode(Path(args.episode).read_bytes()).summary()


def register(subparsers: argparse._SubParsersAction[Any]) -> None:
    parser = subparsers.add_parser(
        "import", help="Convert an explicitly selected trace to an Episode"
    )
    parser.add_argument("session_file", type=Path)
    selection(parser)
    parser.add_argument("--out", required=True, type=Path)
    parser.set_defaults(handler=import_session)
    episode = subparsers.add_parser("episode", help="Inspect an imported Episode")
    commands = episode.add_subparsers(required=True)
    summary = commands.add_parser(
        "show", help="Show counts without displaying message contents"
    )
    summary.add_argument("episode", type=Path)
    summary.set_defaults(handler=show)
