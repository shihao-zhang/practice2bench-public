import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from practice2bench.cli import dispatch
from practice2bench.report.cli import render
from practice2bench.report.core import build_report
from practice2bench.report.diagnostics import diagnostic_lines
from practice2bench.taskpack.coverage import (
    COVERAGE,
    BoundaryRecord,
    boundary_view,
    calibrate,
)
from practice2bench.taskpack.pack import read_state, validate_pack
from practice2bench.taskpack.review import Resolution
from practice2bench.taskpack.samples import ORIGINS, SampleOrigins, sample_digest
from practice2bench.taskpack.storage import write_json

ROOT = Path(__file__).parents[1]
BASE = ROOT / "examples/travel-expense"
TASK = BASE / "task"
ADJACENT = BASE / "task-adjacent"


@pytest.fixture
def task(tmp_path):
    task = tmp_path / "task"
    shutil.copytree(TASK, task)
    (task / ORIGINS).unlink(missing_ok=True)
    (task / COVERAGE).unlink(missing_ok=True)
    return task


@pytest.mark.parametrize(
    "origin,model,vendor,independent",
    [
        ("expert_written", None, None, True),
        ("author_agent", None, None, False),
        ("independent_model", "gemini-test", "google", False),
        ("independent_model", "claude-test", "anthropic", True),
        ("independent_model", "unpinned", "unknown", False),
    ],
)
def test_origin_warning_is_not_a_scoring_gate(task, origin, model, vendor, independent):
    write_json(
        task / ORIGINS,
        {
            "author_models": ["gemini-author"],
            "samples": {
                "alt_correct": {
                    "kind": "alt_correct",
                    "origin": origin,
                    "model": model,
                    "vendor": vendor,
                },
            },
        },
    )
    summary = validate_pack(task, persist=False)
    assert summary["scoring_eligible"]
    assert ("inside_not_independently_tested" not in summary["warnings"]) == independent
    assert bool(summary["samples"]["independent_alternatives"]) == independent


def test_legacy_source_defaults_and_unmeasured_warning(task):
    summary = validate_pack(task, persist=False)
    assert all(
        item["origin"] == "author_agent"
        for item in summary["samples"]["origins"]["samples"].values()
    )
    view = boundary_view(task, summary)
    assert set(view["warnings"]) == {
        "inside_not_independently_tested",
        "samples_not_calibrated",
    }
    assert all(row["coverage"] == "unobserved" for row in view["criteria"])


@pytest.mark.parametrize(
    "record",
    [
        {"origin": "independent_model"},
        {"origin": "independent_model", "model": "claude-test", "vendor": "google"},
        {"origin": "expert_written", "artifact_sha256": "0" * 64},
    ],
)
def test_reject_invalid_or_misidentified_origin(task, record):
    write_json(
        task / ORIGINS,
        {
            "author_models": ["gemini-author"],
            "samples": {"alt_correct": {"kind": "alt_correct", **record}},
        },
    )
    with pytest.raises(ValueError):
        validate_pack(task)


def test_calibration_plan_and_actual_boundary_evidence_match(task):
    write_json(
        task / ORIGINS,
        {
            "samples": {
                "alt_correct": {"kind": "alt_correct", "origin": "expert_written"}
            }
        },
    )
    options = {"judge": "fake", "adjacent": ADJACENT}
    plan = calibrate(task, plan=True, **options)
    assert not (task / COVERAGE).exists()
    with pytest.raises(ValueError, match="--trust-checks"):
        calibrate(task, **options)
    measured = calibrate(task, trust_checks=True, **options)
    assert measured["data_flow_plan"] == plan["data_flow_plan"]
    assert measured["independent_alternatives"] == ["alt_correct"]
    by_id = {row["id"]: row for row in measured["criteria"]}
    assert by_id["total"]["inside"] == ["adjacent", "alt_correct", "should_pass"]
    assert by_id["total"]["outside"] == ["should_fail"]
    assert by_id["group"]["coverage"] == "inside_only"
    assert by_id["invoice"]["needs_human_review"]
    assert "should_fail" not in by_id["group"]["inside"]
    assert not measured["unmeasured_samples"]
    assert not measured["warnings"]
    proof = BoundaryRecord.model_validate_json((task / COVERAGE).read_bytes())
    adjacent = next(o for o in proof.observations if o.sample == "adjacent")
    assert adjacent.artifact_sha256 == sample_digest(
        ADJACENT / "p2b/samples/should_pass"
    )
    assert (
        adjacent.task_revision
        == validate_pack(ADJACENT, persist=False)["revision_sha256"]
    )
    (task / "p2b/samples/alt_correct/review.md").write_text("Updated sample")
    view = boundary_view(task, validate_pack(task, persist=False))
    assert "sample_calibration_stale" in view["warnings"]
    assert all(row["coverage"] == "unobserved" for row in view["criteria"])


def test_published_sample_coverage_golden():
    view = boundary_view(TASK, validate_pack(TASK, persist=False))
    assert view["calibrated_at"] and view["independent_alternatives"] == [
        "alt_anthropic"
    ]
    lines = diagnostic_lines({"boundary_coverage": [view]})
    text = "\n".join(value for _, value in lines) + "\n"
    assert text == (ROOT / "tests/fixtures/boundary.golden.txt").read_text("utf8")


def test_boundary_and_origin_schemas():
    for name, cls in (
        ("sample-origins", SampleOrigins),
        ("boundary", BoundaryRecord),
        ("task-review", Resolution),
    ):
        assert (
            json.loads((ROOT / f"schemas/{name}.json").read_bytes())
            == cls.model_json_schema()
        )


def test_adjacent_checker_change_requires_separate_calibration(tmp_path):
    variant = tmp_path / "adjacent"
    shutil.copytree(ADJACENT, variant)
    check = variant / "p2b/checks/total.py"
    check.write_bytes(check.read_bytes() + b"\n# Changed implementation.\n")
    validate_pack(variant)
    with pytest.raises(ValueError, match="different deterministic check"):
        calibrate(TASK, adjacent=variant, plan=True)


def add_run(
    root,
    name,
    *,
    combo,
    vendor,
    failed=("cap",),
    outcome="valid_fail",
    revision="x",
    task_id="expense",
    ended=None,
    coverage=None,
):
    row = root / name
    stamp = (ended or datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    meta = {
        "run_id": name,
        "task_version": 1,
        "task_id": task_id,
        "started_at": stamp,
        "ended_at": stamp,
        "combo_sha256": combo,
        "model_vendor": vendor,
        "config_sha256": "snapshot",
        "rubric_revision": revision,
    }
    if coverage:
        meta["boundary_coverage"] = coverage
    write_json(row / "meta.json", meta)
    criteria = [
        {
            "id": cid,
            "version": 1,
            "status": "unmet" if cid in failed else "met",
            "violated": cid in failed,
        }
        for cid in ("cap", "group")
    ]
    write_json(
        row / "verdict.json",
        {
            "outcome": outcome,
            "rubric_revision": "same scoring revision",
            "critical_failures": list(failed),
            "criteria": criteria,
        },
    )


def test_two_vendor_common_failure_excluded_without_hiding_counts(tmp_path):
    add_run(tmp_path, "a", combo="A", vendor="openai", failed=("cap", "group"))
    add_run(tmp_path, "b", combo="B", vendor="anthropic")
    add_run(
        tmp_path, "timeout", combo="B", vendor="anthropic", failed=(), outcome="timeout"
    )
    result = build_report([tmp_path], ab=("A", "B"))
    issue = result["suspect_tasks"][0]
    assert issue["criteria"] == ["cap"] and issue["valid_runs"] == 2
    assert (
        issue["vendors"] == ["anthropic", "openai"]
        and "Heuristic" in issue["explanation"]
    )
    report = result["tasks"][0]
    assert (
        report["ab"]["a"]["eligible"] == 0
        and report["configurations"]["B"]["eligible"] == 0
    )
    assert (
        report["configurations"]["B"]["valid_fail"]
        == report["configurations"]["B"]["timeout"]
        == 1
    )
    assert (
        report["ab"]["reason"] == "suspect_task" and report["ab"]["difference"] is None
    )
    assert len(report["critical_failures"]) == 3
    assert "启发式" in render(result, "md") and "疑似题目问题" in render(result, "html")


def test_report_exposes_the_captured_sample_revision(tmp_path):
    frozen = validate_pack(TASK, persist=False)
    view = boundary_view(TASK, frozen)
    add_run(
        tmp_path,
        "one",
        combo="A",
        vendor="openai",
        coverage=view,
        revision=frozen["revision_sha256"],
    )
    report = build_report([tmp_path])
    captured = report["tasks"][0]["boundary_coverage"][0]
    assert captured["pack_revision"] == frozen["revision_sha256"]
    assert captured["criteria"] == view["criteria"]
    variant = next(o for o in captured["observations"] if o["sample"] == "adjacent")
    assert (
        variant["task_revision"]
        == validate_pack(ADJACENT, persist=False)["revision_sha256"]
    )
    page = render(report, "html")
    assert "边界覆盖" in page and "独立盲标" in page and "需人工复核" in page


@pytest.mark.parametrize(
    "vendor,failed,outcome",
    [
        ("openai", ("cap",), "valid_fail"),
        (None, ("cap",), "valid_fail"),
        ("anthropic", ("group",), "valid_fail"),
        ("anthropic", (), "infra_error"),
        ("anthropic", (), "pass"),
    ],
)
def test_missing_vendor_diversity_or_shared_failure_keeps_scores(
    tmp_path, vendor, failed, outcome
):
    add_run(tmp_path, "a", combo="A", vendor="openai")
    add_run(tmp_path, "b", combo="B", vendor=vendor, failed=failed, outcome=outcome)
    result = build_report([tmp_path], ab=("A", "B"))
    assert not result["suspect_tasks"]
    assert result["tasks"][0]["configurations"]["A"]["eligible"] == 1


def test_no_usable_outcome_for_third_combo_prevents_all_failure_claim(tmp_path):
    add_run(tmp_path, "a", combo="A", vendor="openai")
    add_run(tmp_path, "b", combo="B", vendor="anthropic")
    add_run(tmp_path, "c", combo="C", vendor="google", failed=(), outcome="timeout")
    assert not build_report([tmp_path])["suspect_tasks"]


def test_selected_but_unobserved_combination_prevents_screening(tmp_path):
    add_run(tmp_path, "a", combo="A", vendor="openai")
    add_run(tmp_path, "b", combo="B", vendor="anthropic")
    add_run(tmp_path, "c", combo="C", vendor="google", task_id="other")
    assert not build_report([tmp_path], ab=("A", "B", "C"))["suspect_tasks"]


def test_claim_of_independence_considers_all_known_contributing_vendors(task):
    write_json(
        task / ORIGINS,
        {
            "author_models": ["gemini-author"],
            "author_vendors": ["openai"],
            "samples": {
                "alt_correct": {
                    "kind": "alt_correct",
                    "origin": "independent_model",
                    "model": "gpt-editor",
                    "vendor": "openai",
                },
            },
        },
    )
    assert "inside_not_independently_tested" in validate_pack(task)["warnings"]


def test_human_resolution_applies_to_previous_evidence_and_reopens(task, tmp_path):
    root = tmp_path / "runs"
    frozen = validate_pack(task, persist=False)
    same = {"task_id": frozen["id"], "revision": frozen["revision_sha256"]}
    add_run(root, "a", combo="A", vendor="openai", **same)
    add_run(root, "b", combo="B", vendor="anthropic", **same)
    assert build_report([root])["suspect_tasks"]
    verdict = dispatch(
        ["task", "review", str(task), "--resolve", "Confirmed the policy applies."],
        as_json=True,
    )
    assert read_state(task)["task_reviews"][-1] == verdict
    assert verdict["reviewed_at"] and verdict["revision_sha256"] == same["revision"]
    result = build_report([root])
    assert not result["suspect_tasks"]
    assert result["tasks"][0]["configurations"]["A"]["eligible"] == 1
    assert result["tasks"][0]["review"]["resolution"]["note"] == verdict["note"]
    add_run(
        root,
        "b2",
        combo="B",
        vendor="anthropic",
        ended=datetime.now(UTC) + timedelta(seconds=1),
        **same,
    )
    assert build_report([root])["suspect_tasks"]
