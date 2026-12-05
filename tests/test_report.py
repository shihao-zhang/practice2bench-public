import json
import shutil
from pathlib import Path

import pytest

from practice2bench.report.cli import render
from practice2bench.report.core import build_report
from practice2bench.report.statistics import comparison_decision

FIXTURES = Path(__file__).parent / "fixtures"
RUNS = FIXTURES / "runs"


def test_golden_report_and_all_three_decisions():
    report = build_report([RUNS], ab=("cfgA", "cfgB"))
    assert render(report, "md") + "\n" == (FIXTURES / "report.golden.md").read_text(
        encoding="utf-8"
    )
    by_task = {task["id"]: task for task in report["tasks"]}
    assert by_task["improves"]["ab"]["conclusion"] == "B better"
    assert by_task["regresses"]["ab"]["conclusion"] == "B worse"
    noisy = by_task["within-noise"]
    assert noisy["ab"]["conclusion"] == "inconclusive"
    assert noisy["aa"]["observed_spread"] == "1/1"
    assert noisy["ab"]["b"]["eligible"] == 1
    assert noisy["ab"]["b"]["runs"] == 4
    assert [noisy["ab"]["b"][k] for k in ("infra_error", "timeout", "undecidable")] == [
        1,
        1,
        1,
    ]
    assert noisy["critical_failures"] == [
        {"run_id": "within-noise-cfgA-1", "criterion_id": "limit"}
    ]


@pytest.mark.parametrize("mutate", ["criterion", "rubric", "task"])
def test_different_versions_require_rejudging(tmp_path, mutate):
    src = RUNS / "improves-cfgB-1"
    dst = tmp_path / "moved"
    shutil.copytree(src, dst)
    path = dst / "verdict.json"
    data = json.loads(path.read_text())
    if mutate == "criterion":
        data["criteria"][0]["version"] += 1
    elif mutate == "task":
        data["task_version"] = 2
    else:
        data["rubric_revision"] += "-new"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Re-score the original artifacts"):
        build_report([RUNS / "improves-cfgA-1", dst], ab=("cfgA", "cfgB"))


def test_one_baseline_run_is_insufficient():
    report = build_report(
        [RUNS / "improves-cfgA-1", RUNS / "improves-cfgB-1"], ab=("cfgA", "cfgB")
    )
    assert report["tasks"][0]["ab"]["conclusion"] == "inconclusive"
    assert report["tasks"][0]["aa"]["observed_spread"] is None


def test_identical_effective_configs_prevent_attribution(tmp_path):
    for name in ("improves-cfgA-1", "improves-cfgA-2", "improves-cfgB-1"):
        directory = tmp_path / name
        shutil.copytree(RUNS / name, directory)
        path = directory / "meta.json"
        meta = json.loads(path.read_text())
        meta["effective_config_sha256"] = "same-effective-configuration"
        path.write_text(json.dumps(meta))
    report = build_report([tmp_path], ab=("cfgA", "cfgB"))
    conclusion = report["tasks"][0]["ab"]
    assert conclusion["conclusion"] == "inconclusive"
    assert conclusion["attribution"] == "same_effective_configuration"
    assert "有效设置相同，差异不足以归因" in render(report, "md")


def test_render_escapes_untrusted_output():
    report = build_report([RUNS / "improves-cfgA-1"])
    report["tasks"][0]["runs"][0]["criteria"][0]["reason"] = "<script>alert(1)</script>"
    assert "<script>" not in render(report, "html")
    assert "&lt;script&gt;" in render(report, "md")


def test_incomplete_runs_are_visible_errors(tmp_path):
    (tmp_path / "meta.json").write_text("{}")
    with pytest.raises(ValueError, match="Invalid run"):
        build_report([tmp_path])


def test_separate_baseline_keeps_AA_runs_out_of_AB_rate(tmp_path):
    paths = []
    for index in range(2):
        path = tmp_path / str(index)
        shutil.copytree(RUNS / "improves-cfgA-1", path)
        meta = json.loads((path / "meta.json").read_text())
        meta.update(
            run_id="baseline-" + str(index), started_at=f"2026-09-01T00:0{index}:00Z"
        )
        (path / "meta.json").write_text(json.dumps(meta))
        paths.append(path)
    roots = [RUNS / "improves-cfgA-1", RUNS / "improves-cfgB-1"]
    result = build_report(roots, ab=("cfgA", "cfgB"), baseline_roots=paths)["tasks"][0]
    assert result["aa"]["counts"]["eligible"] == 2
    assert result["ab"]["a"]["eligible"] == 1
    assert result["ab"]["reason"] == "insufficient_samples"
    assert [row["phase"] for row in result["runs"]].count("baseline") == 2
    with pytest.raises(ValueError, match="separate runs"):
        build_report(roots, ab=("cfgA", "cfgB"), baseline_roots=roots)


@pytest.mark.parametrize(
    "a,b,reason,p",
    [
        ((4, 4), (3, 4), "insufficient_samples", 1.0),
        ((0, 2), (1, 1), "insufficient_samples", 1 / 3),
        ((5, 5), (2, 5), "not_significant", 0.167),
        ((5, 5), (0, 5), None, 0.008),
        ((10, 10), (5, 10), None, 0.033),
        ((10, 10), (6, 10), "not_significant", 0.087),
    ],
)
def test_six_review_scenarios(a, b, reason, p):
    counts_a = {"passed": a[0], "eligible": a[1]}
    counts_b = {"passed": b[0], "eligible": b[1]}
    baseline = {"counts": counts_a, "observed_spread": "0/1"}
    result = comparison_decision(counts_a, counts_b, baseline, False)
    assert result["reason"] == reason
    assert result["p_value"] == pytest.approx(p, abs=0.0005)
    assert result["conclusion"] == ("B worse" if reason is None else "inconclusive")


@pytest.mark.parametrize(
    "n,spread,reason",
    [
        (3, "0/1", "insufficient_samples"),
        (4, "1/1", "within_aa_spread"),
        (4, "0/1", None),
    ],
)
def test_aa_gate_at_four_runs_and_equal_spread(n, spread, reason):
    a = {"passed": 0, "eligible": 5}
    b = {"passed": 5, "eligible": 5}
    baseline = {"counts": {"eligible": n}, "observed_spread": spread}
    result = comparison_decision(a, b, baseline, False)
    assert result["reason"] == reason
    assert result["conclusion"] == ("B better" if reason is None else "inconclusive")
