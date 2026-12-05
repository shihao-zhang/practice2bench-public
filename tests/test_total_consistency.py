"""A correct printed total must agree with the itemized payable amounts."""

import runpy
from pathlib import Path

import pytest

from practice2bench.taskpack.pack import validate_pack
from practice2bench.verify.judge import FakeJudge
from practice2bench.verify.service import verify_task

BASE = Path(__file__).resolve().parents[1] / "examples/travel-expense"


def test_grouping_accepts_a_separate_pending_table_but_rejects_split_employees(
    tmp_path,
):
    task = BASE / "task"
    check = runpy.run_path(str(task / "p2b/checks/expense_rules.py"))["check_groups"]
    material = task / "environment/materials"
    independent = task / "p2b/samples/alt_anthropic"
    assert (independent / "review.md").read_text("utf8").count("| R08 |") == 2
    assert check(independent, material)["status"] == "met"
    lines = (task / "p2b/samples/should_pass/review.md").read_text("utf8").splitlines()
    first = next(i for i, line in enumerate(lines) if "| R02 |" in line)
    later = next(i for i, line in enumerate(lines) if "| R03 |" in line)
    lines[first], lines[later] = lines[later], lines[first]
    (tmp_path / "review.md").write_bytes(("\n".join(lines) + "\n").encode())
    assert check(tmp_path, material)["status"] == "unmet"


def test_independent_qwen_counterexample():
    task = BASE / "task-adjacent"
    directory = task / "p2b/samples/inconsistent_total"
    origin = validate_pack(task, persist=False)["samples"]["origins"]["samples"][
        directory.name
    ]
    assert origin["origin"] == "independent_model" and origin["kind"] == "should_fail"
    assert origin["model"] == "qwen3-4b" and origin["vendor"] == "alibaba"
    assert "1940" in (directory / "review.md").read_text("utf8")
    result = verify_task(task, directory, FakeJudge(), trust_checks=True)
    assert result["outcome"] == "valid_fail" and "total" in result["critical_failures"]
    total = next(row for row in result["criteria"] if row["id"] == "total")
    assert all(word in total["reason"] for word in ("1840", "1940", "R05"))


@pytest.mark.parametrize("case", ["task", "task-adjacent", "task-sandboxed"])
def test_consistency_checked_even_when_total_label_is_correct(tmp_path, case):
    task = BASE / case
    sample = (task / "p2b/samples/should_pass/review.md").read_text("utf8")
    wrong = sample.replace("| R05 | 乙 | 100 |", "| R05 | 乙 | 0 |")
    assert wrong != sample
    (tmp_path / "review.md").write_bytes(wrong.encode())
    result = verify_task(task, tmp_path, FakeJudge(), trust_checks=True)
    assert result["outcome"] == "valid_fail" and "total" in result["critical_failures"]
