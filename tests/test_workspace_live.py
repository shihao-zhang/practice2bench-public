"""Live acceptance using a fresh task instance whose answer is absent from the prompt."""

import os
import secrets

import pytest

from practice2bench.harness.registry import get_harness
from practice2bench.workspace.run import events, perform


@pytest.mark.live
def test_fresh_cleared_total(tmp_path):
    spec = os.environ.get("P2B_LIVE_WORKSPACE")
    if not spec:
        pytest.skip("set P2B_LIVE_WORKSPACE=harness:model to exercise a real tool loop")
    name, model = spec.split(":", 1)
    root = tmp_path / "work"
    inputs = root / "materials"
    inputs.mkdir(parents=True)
    invoices = {f"R{i}": 1000 + secrets.randbelow(9000) for i in range(8)}
    cleared = secrets.SystemRandom().sample(list(invoices), 5)
    (inputs / "cleared.txt").write_text("\n".join(cleared))
    (inputs / "invoices.csv").write_text(
        "id,cents\n" + "".join(f"{i},{v}\n" for i, v in invoices.items())
    )
    expected = sum(invoices[i] for i in cleared)
    log = tmp_path / "events"
    prompt = (
        b"Use only p2b workspace MCP tools. Read materials/cleared.txt using read_file. "
        b"Use run_sql on materials/invoices.csv (table data, columns id,cents) to compute the integer sum of cents for those IDs. "
        b"Use write_file to save the integer, with no commentary, to artifacts/total.txt."
    )
    result = perform(
        get_harness(name), prompt, root, log, 300, {"model": model}, ["total.txt"]
    )
    assert int(result.files["total.txt"].strip()) == expected
    calls = [e["tool"] for e in events(log) if e["status"] == "ok"]
    assert calls.index("read_file") < calls.index("run_sql") < calls.index("write_file")
