"""Opt-in smoke trials. Set P2B_LIVE_<HARNESS>_MODEL for each enabled CLI."""

import json
import os
from pathlib import Path

import pytest

from practice2bench.harness.combo import Combo
from practice2bench.harness.registry import get_harness
from practice2bench.run.service import run_combos

TASK = Path(__file__).resolve().parents[1] / "examples/travel-expense/task"
pytestmark = pytest.mark.live


def profile(home, name, model, endpoint):
    settings = {"model": model}
    if name == "claude-code":
        file = home / "settings.json"
        if endpoint:
            settings["env"] = {"ANTHROPIC_BASE_URL": endpoint}
    elif name == "opencode":
        file = home / "opencode.json"
        if endpoint:
            settings["providers"] = {"local": {"settings": {"baseURL": endpoint}}}
    else:
        file = home / "antigravity-cli/settings.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(json.dumps(settings).encode())


@pytest.mark.parametrize("name", ["claude-code", "opencode", "antigravity"])
def test_live_document_trial(name, tmp_path):
    prefix = "P2B_LIVE_" + name.upper().replace("-", "_")
    model = os.environ.get(prefix + "_MODEL")
    endpoint = os.environ.get(prefix + "_ENDPOINT")
    if not model:
        pytest.skip(f"Set {prefix}_MODEL to exercise this installed harness")
    adapter = get_harness(name)
    version = adapter.identify()
    assert version
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    profile(home, name, model, endpoint)
    file = project / adapter.instructions[0]
    file.write_text("Apply the supplied policy to every row.")
    snapshots = [tmp_path / s for s in ("A", "B", "A-restored")]
    original = adapter.snapshot(snapshots[0], home, project, tmp_path)
    file.write_text("List only the sum.")
    changed = adapter.snapshot(snapshots[1], home, project, tmp_path)
    assert changed["config_sha256"] != original["config_sha256"]
    adapter.restore(snapshots[0], home, project, tmp_path)
    restored = adapter.snapshot(snapshots[2], home, project, tmp_path)
    assert restored["config_sha256"] == original["config_sha256"]
    combo = Combo.from_snapshot(snapshots[2], harness=name, model=model)
    out = tmp_path / "runs"
    args = (TASK, [combo], out, 1, 240, 300)
    plan = run_combos(*args, plan_only=True, trust_checks=True)
    assert not out.exists()
    if endpoint:
        assert plan["provider"] == endpoint
    trial = run_combos(*args, trust_checks=True)
    row = trial["runs"][0]
    assert row["outcome"] in ("pass", "valid_fail", "undecidable"), row
    folder = out / row["run_id"]
    meta = json.loads((folder / "meta.json").read_bytes())
    verdict = json.loads((folder / "verdict.json").read_bytes())
    assert meta["data_flow_plan"] == plan and meta["canary_intact"]
    assert meta.get("actual_model") and len(verdict["criteria"]) == 6
    assert (folder / "artifacts/review.md").stat().st_size
    print(
        json.dumps(
            {
                "harness": name,
                "version": version,
                "requested": model,
                "actual": meta["actual_model"],
                "endpoint": plan["provider"],
                "outcome": row["outcome"],
                "criteria": len(verdict["criteria"]),
                "plan_equal": True,
                "canary_intact": True,
                "restored": True,
            }
        )
    )
