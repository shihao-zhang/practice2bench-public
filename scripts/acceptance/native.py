"""Linux trial with two native CLIs and a local Qwen inference server."""

import json
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

root = Path("examples/travel-expense")
server = "http://127.0.0.1:8080"


def check_server(endpoint=server):
    assert {name for _, name in socket.if_nameindex()} == {"lo"}
    deadline = time.monotonic() + 120
    while True:
        try:
            with urllib.request.urlopen(endpoint + "/health", timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def cli(*args, timeout=1050):
    command = ["p2b", *map(str, args), "--json"]
    proc = subprocess.run(
        command, capture_output=True, encoding="utf-8", timeout=timeout, check=False
    )
    if proc.returncode:
        raise RuntimeError(
            f"{command[1]} failed: {proc.stdout[-700:]} {proc.stderr[-700:]}"
        )
    return json.loads(proc.stdout)


def create_profile(harness, temp, *, endpoint=server, model="qwen3-8b"):
    home = temp / "home"
    home.mkdir()
    if harness == "claude-code":
        filename = "settings.json"
        content = {"env": {"ANTHROPIC_BASE_URL": endpoint}, "model": model}
    else:
        filename = "opencode.json"
        content = {
            "providers": {
                "local": {
                    "package": "@opencode/ai/providers/openai-compatible",
                    "settings": {"baseURL": endpoint + "/v1"},
                    "models": {model: {"name": model}},
                }
            },
            "model": "local/" + model,
        }
        model = "local/" + model
    (home / filename).write_text(json.dumps(content), encoding="utf-8")
    snapshot = temp / "snapshot"
    combo = temp / "combo.yaml"
    cli(
        "snapshot",
        "--harness",
        harness,
        "--home",
        home,
        "--user-root",
        temp,
        "--project",
        temp,
        "--out",
        snapshot,
    )
    cli(
        "combo",
        "create",
        "--harness",
        harness,
        "--snapshot",
        snapshot,
        "--model",
        model,
        "--out",
        combo,
    )
    return combo


def prove_tool_loop(harness, temp):
    from practice2bench.harness.registry import get_harness
    from practice2bench.workspace.run import events, perform

    work = temp / "small"
    work.mkdir()
    amounts = [secrets.randbelow(300) + 50 for _ in range(2)]
    (work / "claims.csv").write_text("price\n" + "".join(f"{x}\n" for x in amounts))
    model = "qwen3-8b"
    runtime = {"model": model, "local_endpoint": server}
    if harness == "opencode":
        runtime = {"model": "local/" + model, "local_endpoint": server + "/v1"}
    log = temp / "small.jsonl"
    prompt = b"Use the p2b MCP tools. First call read_file(path='claims.csv'), then run_sql(path='claims.csv', query='SELECT SUM(price) FROM data'), then write_file(path='artifacts/total.txt', text=the numeric result as a string). Wait for the tool to confirm saved, then finish."
    delivery = perform(
        get_harness(harness), prompt, work, log, 400, runtime, ["total.txt"]
    )
    calls = [(e["tool"], e["status"]) for e in events(log)]
    print(
        "smaller tool-loop probe",
        harness,
        delivery.invocation.actual_model,
        calls,
        delivery.files,
    )
    assert {("read_file", "ok"), ("run_sql", "ok"), ("write_file", "ok")} <= set(calls)
    assert int(float(delivery.files["total.txt"].strip())) == sum(amounts)


def trial(harness, mode, temp, adjacent=False):
    combo = create_profile(harness, temp)
    task = root / ("task" if mode == "none" else "task-sandboxed")
    if adjacent:
        task = root / "task-adjacent"
    out = temp / "runs"
    args = [
        "run",
        task,
        "--combo",
        combo,
        "--out",
        out,
        "--trust-checks",
        "--timeout",
        "900",
        "--budget",
        "980",
    ]
    plan = cli(*args, "--plan")
    run = cli(*args)["runs"][0]
    folder = out / run["run_id"]
    meta = json.loads((folder / "meta.json").read_text())
    verdict = json.loads((folder / "verdict.json").read_text())
    log = folder / "tool-events.jsonl"
    if log.is_file():
        for line in log.read_text().splitlines():
            event = json.loads(line)
            if event["status"] != "ok":
                print(
                    "Synthetic tool error",
                    event["tool"],
                    event.get("error"),
                    event["args"],
                )
    sequence = (
        [json.loads(row)["tool"] for row in log.read_text().splitlines()]
        if log.exists()
        else []
    )
    print(
        json.dumps(
            {
                "harness": harness,
                "harness_version": meta["harness_version"],
                "mode": mode,
                "actual_model": meta["actual_model"],
                "outcome": verdict["outcome"],
                "canary": meta["canary_intact"],
                "tool_calls": sequence,
                "plan_match": meta["data_flow_plan"] == plan,
                "criteria": len(verdict["criteria"]),
            }
        )
    )
    assert meta["canary_intact"] and meta["data_flow_plan"] == plan
    assert "qwen3-8b" in meta["actual_model"].lower()
    assert len(verdict["criteria"]) == 6
    document = folder / "artifacts/review.md"
    if mode == "sandboxed" and (
        not document.is_file()
        or not {"read_file", "run_sql", "write_file"} <= set(sequence)
    ):
        print("Travel submission incomplete. Checking tool availability separately.")
        prove_tool_loop(harness, temp)
        return
    assert document.stat().st_size
    if document.is_file():
        print(
            "SYNTHETIC_DOCUMENT "
            + json.dumps(
                {
                    "task": task.name,
                    "revision": meta["rubric_revision"],
                    "harness": harness,
                    "model": meta["actual_model"],
                    "prompt_sha256": plan["prompt_sha256"],
                    "text": (folder / "artifacts/review.md").read_text("utf-8"),
                }
            )
        )
    assert len(verdict["criteria"]) == 6
    if mode == "sandboxed":
        assert {"read_file", "run_sql", "write_file"} <= set(sequence)


if __name__ == "__main__":
    check_server()
    failures = []
    for harness in sys.argv[1:] or ["claude-code", "opencode"]:
        for mode in ("none", "sandboxed", "adjacent"):
            if mode == "adjacent" and harness != "opencode":
                continue
            with tempfile.TemporaryDirectory() as work:
                print(harness, mode, flush=True)
                try:
                    trial(
                        harness,
                        "none" if mode == "adjacent" else mode,
                        Path(work),
                        mode == "adjacent",
                    )
                except (
                    AssertionError,
                    OSError,
                    RuntimeError,
                    ValueError,
                    KeyError,
                    AttributeError,
                ) as exc:
                    failures.append(f"{harness}/{mode}: {exc}")
                    print(failures[-1], flush=True)
    if failures:
        raise SystemExit("\n".join(failures))
