"""Command line entry point shared by all practice2bench workflows."""

import argparse
import importlib
import json
import sys
from collections.abc import Sequence

import yaml

from practice2bench import __version__, demo


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise ValueError(message)


def dispatch(args: Sequence[str], *, as_json: bool) -> object:
    parser = Parser(
        prog="p2b", description="Build, run, and review expert-authored tasks."
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--json", action="store_true", help="emit structured JSON (any position)"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name in (
        "harness",
        "episode",
        "slicing",
        "taskpack",
        "verify",
        "run",
        "report",
    ):
        importlib.import_module(f"practice2bench.{name}.cli").register(commands)
    demo.register(commands)
    options = parser.parse_args(args)
    options.json = as_json
    return options.handler(options)


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in args
    args = [arg for arg in args if arg != "--json"]
    try:
        result = dispatch(args, as_json=as_json)
        if isinstance(result, str) and not as_json:
            print(result)
        else:
            print(json.dumps(result, ensure_ascii=False, indent=None if as_json else 2))
        if isinstance(result, dict):
            rows = result.get("runs", []) if args[:1] == ["run"] else [result]
            if any(row.get("outcome") in {"infra_error", "timeout"} for row in rows):
                return 3
    except (KeyError, IndexError, TypeError) as exc:
        print(
            json.dumps(
                {"error": f"Malformed input structure: {exc}"}, ensure_ascii=False
            ),
            file=sys.stderr,
        )
        return 2
    except (ValueError, OSError, yaml.YAMLError) as exc:
        detail = {"error": str(exc)}
        if kind := getattr(exc, "kind", None):
            detail["kind"] = str(kind)
        print(json.dumps(detail, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
