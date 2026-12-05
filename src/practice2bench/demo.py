"""Replay the published, explicitly synthetic expert decisions."""

import argparse
import hashlib
import json
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from practice2bench.harness.cli import HarnessRequired
from practice2bench.taskpack.samples import ORIGINS, read_origins
from practice2bench.taskpack.storage import bundled_path, load_yaml, write_yaml

# These are the only executable example files trusted by this distribution.
_TRAVEL_CHECKS = {
    "expense_rules.py": "eae164df7f38f14d9e9af3a2bab9b607d1db746202bcbb900203901b8a01fa0b",
    "group.py": "58001e4895272c26fd23482f6a094af6a7d4d6e56b98c94b02a7b865c38aafb3",
    "lodging.py": "8015d0faf09c8d26ee5b99bb33faf2bfe85b035c2f81ad6451fa6e68f22232ed",
    "meal.py": "ebf5d5ec0ae6ae4f6bf15d753f2b328cc4b6b2d33191f7f64bc44a37d97cc391",
    "total.py": "be1458b168a4a9ab183ffc584fee1c37f43faea5289272332f7fc1dc1c01f861",
}


def published_checks(source: Path) -> dict[str, bytes]:
    """Load the exact assessed bytes, without trusting a caller-selected tree."""
    result: dict[str, bytes] = {}
    for name, expected in _TRAVEL_CHECKS.items():
        data = bundled_path(source, f"p2b/checks/{name}").read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"untrusted_checks: published demo check differs: {name}")
        result[name] = data
    return result


def register(commands: Any) -> None:
    parser = commands.add_parser(
        "demo", help="replay the published synthetic travel task"
    )
    parser.add_argument(
        "--example",
        type=Path,
        default=Path("examples/travel-expense"),
        help="synthetic example directory in the checkout",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="new replay directory, defaults to a fresh directory under runs/",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="grade the recordings locally and skip the live run",
    )
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--harness", help="harness for the live trial")
    parser.add_argument("--model", help="pinned model for the live trial")
    parser.add_argument("--judge", help="independent judge as HARNESS:MODEL")
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> str | dict[str, Any]:
    from practice2bench.cli import dispatch

    def cli(*arguments: str | Path) -> dict[str, Any]:
        value = dispatch([str(x) for x in arguments], as_json=True)
        if not isinstance(value, dict):
            raise TypeError("Expected a structured command result")
        return value

    start = time.monotonic()
    selected = args.out or Path("runs") / ("demo-" + uuid.uuid4().hex)
    out, ex = selected.resolve(), args.example.resolve()
    if args.runs <= 0 or out.exists():
        raise ValueError("Choose a new replay directory and a positive run count")
    if ex.is_relative_to(out) or out.is_relative_to(ex):
        raise ValueError("Put the replay outside the source example")
    source = ex / "task"
    original = load_yaml(source / "p2b/task.yaml")
    if original["id"] != "travel-expense-001" or original["family"] != "travel-expense":
        raise ValueError("The demo replays the published synthetic travel family only")
    if not args.offline and not args.harness:
        raise HarnessRequired("A live demo requires an explicit --harness")
    checks = published_checks(source)
    trace_source = json.loads(bundled_path(ex, "trace/source.json").read_bytes())
    out.mkdir(parents=True)
    ep, sl, pack = out / "episode.json", out / "slice", out / "task"
    cli(
        "import",
        ex / "trace/session.jsonl",
        "--harness",
        trace_source["harness"],
        "--out",
        ep,
    )
    summary = cli("episode", "show", ep)
    cut = cli(
        "slice",
        ep,
        "--t0",
        "8",
        "--t1",
        "9",
        "--materials",
        ex / "materials",
        "--final",
        ex / "final",
        "--test-point",
        "full_delivery",
        "--out",
        sl,
    )
    # The recorded simulated expert explicitly attested these two materials.
    cli("slice", "attest", sl)
    cli(
        "pack",
        "init",
        sl,
        "--id",
        original["id"],
        "--family",
        original["family"],
        "--out",
        pack,
    )
    if cli("author", "context", pack, "--plan")["revealed"] or cli(
        "author", "context", pack
    ).get("final_candidate"):
        raise ValueError("Candidate unexpectedly present in the blind context")
    for name in ("instruction.md", "p2b/criteria.yaml", "p2b/interview.md"):
        shutil.copyfile(source / name, pack / name)
    task_file = pack / "p2b/task.yaml"
    metadata = load_yaml(task_file)
    metadata["difficulty_source"] = original["difficulty_source"]
    write_yaml(task_file, metadata)
    for name, data in checks.items():
        (pack / "p2b/checks" / name).write_bytes(data)
    cli("author", "reveal", pack)
    if not cli("author", "context", pack, "--plan")["revealed"]:
        raise ValueError("Candidate was unavailable after reveal")
    origins = read_origins(source)
    for label in origins.samples:
        if label == "should_pass":
            continue
        shutil.copytree(
            source / "p2b/samples" / label,
            pack / "p2b/samples" / label,
            dirs_exist_ok=True,
        )
    shutil.copyfile(source / "p2b/fake-judge.json", pack / "p2b/fake-judge.json")
    if (source / ORIGINS).exists():
        shutil.copyfile(source / ORIGINS, pack / ORIGINS)
    validation = cli("pack", "validate", pack)
    calibration = cli("pack", "calibrate", pack, "--judge", "fake")
    samples = calibration["sample_results"]
    if not {"should_pass", "should_fail", "alt_correct"} <= samples.keys():
        raise ValueError("Published replay requires the three original samples")
    for label, decision in samples.items():
        if decision["outcome"] != (
            "valid_fail" if origins.samples[label].kind == "should_fail" else "pass"
        ):
            raise ValueError(f"Unexpected {label} outcome: {decision['outcome']}")
    live = None
    if not args.offline:
        with tempfile.TemporaryDirectory(prefix="p2b-profile-") as temp:
            roots = Path(temp)
            home = roots / "harness"
            home.mkdir()
            (home / "AGENTS.md").write_text(
                "Follow the supplied policy and document each adjustment.",
                encoding="utf-8",
            )
            (home / "config.toml").write_text(
                'model_reasoning_effort = "low"\n', encoding="utf-8"
            )
            harness = args.harness
            cli(
                "snapshot",
                "--harness",
                harness,
                "--project",
                roots,
                "--user-root",
                roots,
                "--home",
                home,
                "--out",
                out / "config",
            )
        model = ["--model", args.model] if args.model else []
        combo = cli(
            "combo",
            "create",
            "--harness",
            harness,
            "--snapshot",
            out / "config",
            "--out",
            out / "combo.yaml",
            *model,
        )
        command = [
            "run",
            pack,
            "--combo",
            out / "combo.yaml",
            "--out",
            out / "runs",
            "--runs",
            str(args.runs),
            "--timeout",
            "120",
            "--budget",
            str(240 * args.runs),
        ]
        if args.judge:
            command.extend(["--judge", args.judge])
        plan = cli(*command, "--plan")
        (out / "plan.json").write_text(
            json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        live = cli(*command)
        report = cli(
            "report", out / "runs", "--aa", combo["combo_sha256"], "--format", "json"
        )
        (out / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if len(live["runs"]) != args.runs or any(
            r["outcome"] not in {"pass", "valid_fail", "undecidable"}
            for r in live["runs"]
        ):
            raise ValueError(
                f"Inspect the retained live results: {out / 'report.json'}"
            )
    elapsed = round(time.monotonic() - start, 2)
    if args.json:
        return {
            "output_dir": str(selected),
            "episode": summary,
            "fidelity": cut["fidelity"],
            "criteria": validation["criteria_count"],
            "samples": samples,
            "live": live,
            "elapsed_seconds": elapsed,
        }
    lines = [
        f"Replay files under {selected}",
        f"Episode: {summary['episode_id']} ({summary['events']} events)",
        f"Material fidelity: {cut['fidelity']}",
        f"Frozen criteria: {validation['criteria_count']}",
    ]
    lines.extend(
        f"{label} {v['outcome']} {v['critical_failures']}"
        for label, v in samples.items()
    )
    if live is not None:
        lines.append(f"Live runs: {live['runs']}\nReport: {out / 'report.json'}")
    lines.append(f"Elapsed: {elapsed} seconds")
    return "\n".join(lines)
