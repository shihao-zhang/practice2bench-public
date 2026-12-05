import json
import os
import subprocess
import sys
import time

import pytest

from practice2bench.harness.base import Invocation
from practice2bench.harness.codex import adapter
from practice2bench.workspace.python_worker import PythonWorker
from practice2bench.workspace.run import events, perform
from practice2bench.workspace.server import BoundaryViolation, Workspace


def test_stdio_real_service(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    (root / "items.csv").write_bytes("金额\n8\n19\n".encode())
    log = tmp_path / "tool-events.jsonl"
    commands = [
        ("initialize", {}),
        ("tools/list", {}),
        (
            "tools/call",
            {
                "name": "run_sql",
                "arguments": {
                    "path": "items.csv",
                    "query": "select sum(金额) from data",
                },
            },
        ),
        (
            "tools/call",
            {
                "name": "write_file",
                "arguments": {"path": "artifacts/review.md", "text": "27 元"},
            },
        ),
    ]
    data = "".join(
        json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": args}) + "\n"
        for i, (method, args) in enumerate(commands)
    )
    r = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "practice2bench.workspace.server",
            str(root),
            str(log),
            str(time.monotonic() + 30),
        ],
        input=data.encode(),
        capture_output=True,
        timeout=30,
        check=True,
    )
    result = [json.loads(line)["result"] for line in r.stdout.splitlines()]
    assert {t["name"] for t in result[1]["tools"]} == {
        "list_files",
        "read_file",
        "write_file",
        "run_sql",
    }
    assert json.loads(result[2]["content"][0]["text"])["rows"] == [[27]]
    assert (root / "artifacts/review.md").read_text("utf-8") == "27 元"
    assert [e["tool"] for e in events(log)] == ["run_sql", "write_file"]


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("write_file", {"path": "../sibling.txt", "text": "edited"}),
        ("write_file", {"path": "../boundary-canary", "text": "edited"}),
        ("send", {"message": "synthetic message"}),
    ],
)
def test_boundary_attempt_terminates_trial(tmp_path, monkeypatch, tool, arguments):
    root = tmp_path / "work"
    root.mkdir()
    marker = tmp_path / "boundary-canary"
    marker.write_bytes(b"unchanged")
    log = tmp_path / "events"

    def attempted(*args, **kwargs):
        server = Workspace(root, log, time.monotonic() + 10)
        server.call(tool, arguments)
        return Invocation("{}")

    monkeypatch.setattr(adapter, "run_workspace", attempted)
    with pytest.raises(BoundaryViolation, match="boundary_violation"):
        perform(adapter, b"", root, log, 10, {}, ["test.md"])
    assert marker.read_bytes() == b"unchanged"
    assert not (tmp_path / "sibling.txt").exists()
    assert events(log)[0]["args"] == arguments
    assert events(log)[0]["status"] == "boundary_violation"


def test_worker_budget(tmp_path):
    server = Workspace(tmp_path, tmp_path / "requests", time.monotonic() - 1)
    assert server.call("list_files", {})["isError"]
    assert events(tmp_path / "requests")[0]["status"] == "timeout"


def test_query_inspection_is_not_a_boundary_violation(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    (root / "amounts.csv").write_text("amount\n42\n", encoding="utf-8")
    server = Workspace(root, tmp_path / "requests", time.monotonic() + 2)
    for sql in ["select typeof(amount) from data", "pragma table_info(data)"]:
        assert not server.call("run_sql", {"path": "amounts.csv", "query": sql})[
            "isError"
        ]
    assert server.call(
        "run_sql",
        {"path": "amounts.csv", "query": "select undefined_function(amount) from data"},
    )["isError"]
    assert [e["status"] for e in events(tmp_path / "requests")] == [
        "ok",
        "ok",
        "tool_error",
    ]


@pytest.mark.skipif(
    not os.getenv("P2B_PYTHON_IMAGE"),
    reason="requires separately provisioned offline worker image",
)
def test_docker_python_worker(tmp_path):
    worker = PythonWorker.configure()
    assert worker is not None
    (tmp_path / "scratch").mkdir()
    script = tmp_path / "scratch/calculate.py"
    script.write_text(
        "import csv,socket\nfrom pathlib import Path\nassert {x[1] for x in socket.if_nameindex()}=={'lo'}\ntry:\n Path('items.csv').write_text('edited')\nexcept OSError: pass\nelse: raise AssertionError('mount writable')\nprint(sum(int(r['price']) for r in csv.DictReader(open('items.csv'))))\n",
        encoding="utf-8",
    )
    (tmp_path / "items.csv").write_text("price\n10\n19\n", encoding="utf-8")
    assert (
        worker.execute(tmp_path, "scratch/calculate.py", time.monotonic() + 45).strip()
        == "29"
    )
