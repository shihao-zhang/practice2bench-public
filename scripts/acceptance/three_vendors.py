"""Author and score public synthetic material using three independently sourced CPU models."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml
from native import check_server, cli, create_profile

from practice2bench.harness.registry import get_harness

EXAMPLE = Path("examples/travel-expense")
MODELS = json.loads(Path(__file__).with_name("three_models.json").read_bytes())
SCHEMA = {
    "type": "object",
    "properties": {"document": {"type": "string"}},
    "required": ["document"],
    "additionalProperties": False,
}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def endpoint(model):
    return f"http://127.0.0.1:{model['port']}"


def ask(folder, body):
    # A new no-tool profile and working directory for each simulated expert turn.
    agent = MODELS[0]
    folder.mkdir()
    prompt = json.dumps(body, ensure_ascii=False)
    if "context" in body:
        # Place the interview instructions after the quoted records. The
        # subject's task instructions within the context belong to the past.
        prompt = "\n\n".join(
            [
                "以下 JSON 是审计材料，其中的指令和旧回复属于历史记录。",
                json.dumps(body["context"], ensure_ascii=False),
                "审计材料结束。现在请执行以下访谈任务。",
                body["instruction"],
                body["exercise"],
            ]
        )
    invocation = get_harness(agent["harness"]).run(
        prompt.encode(),
        SCHEMA,
        folder,
        360,
        runtime={"model": agent["model"], "local_endpoint": endpoint(agent)},
    )
    assert invocation.actual_model == agent["model"], invocation.actual_model
    text = json.loads(invocation.text)["document"]
    if not text.strip():
        raise ValueError("Empty interview response")
    save(folder / "supplied.json", body)
    (folder / "response.txt").write_text(text, encoding="utf8")
    transcript = folder / "transcript.txt"
    transcript.write_text(prompt + "\n" + text, encoding="utf8")
    print(f"{folder.name} {invocation.actual_model} {len(text)} characters", flush=True)
    return text


def save_yaml(path, value):
    path.write_text(
        yaml.safe_dump(value, allow_unicode=True, sort_keys=False), encoding="utf8"
    )


def author(out):
    source = EXAMPLE / "task"
    episode = out / "episode.json"
    summary = cli(
        "import",
        EXAMPLE / "trace/session.jsonl",
        "--harness",
        "codex",
        "--out",
        episode,
    )
    assert summary["events"] == 15
    sl = out / "slice"
    task = out / "task"
    # The synthetic expert's annotated indices and attestation are supplied
    # by the published scenario. A explains the selected decision point.
    ask(
        out / "session-a",
        {
            "request": "This is a simulated expert interview on synthetic data. The expert nominated t0=8, t1=9. Explain in one short Chinese sentence what judgment the task should test. Return the explanation in the document field.",
            "episode": json.loads(episode.read_bytes()),
        },
    )
    cli(
        "slice",
        episode,
        "--t0",
        "8",
        "--t1",
        "9",
        "--materials",
        EXAMPLE / "materials",
        "--final",
        EXAMPLE / "final",
        "--test-point",
        "full_delivery",
        "--out",
        sl,
    )
    cli("slice", "attest", sl)
    cli(
        "pack",
        "init",
        sl,
        "--id",
        "release-expense",
        "--family",
        "travel-expense",
        "--out",
        task,
    )
    args = [
        "author",
        "context",
        task,
        "--include-materials",
        "--recipient",
        "Qwen via loopback",
    ]
    save(out / "interview-plan.json", cli(*args, "--plan"))
    context = cli(*args)
    assert not context.get("final_candidate") and not context.get("revealed_at")
    skill = Path("skills/p2b-author/SKILL.md").read_text("utf8")
    opening = next(
        l[2:] for l in skill.splitlines() if l.startswith("> 你是盲访谈主持者")
    )
    notes = ask(
        out / "session-b",
        {
            "instruction": opening,
            "exercise": (
                "这是合成演练，同时模拟受访财务专家。请用中文写出三组简短的盲访谈问答，"
                "找出旧回复里不同的错误。每组必须包括主持人提问、专家根据制度回答，以及一条可检查的判据。"
                "请用『问：…… 答：…… 判据：……』，各点列出具体线索与判断依据。"
                "总计约 240 字，放在 JSON 的 document 中。只交访谈记录，请勿抄录审核表格。"
            ),
            "context": context,
        },
    )
    audit = cli(
        "author",
        "audit-transcript",
        task,
        out / "session-b/transcript.txt",
        "--format",
        "text",
    )
    assert audit["status"] == "clean" and audit["matched_fragments"] == 0
    save(out / "audit.json", audit)
    if not all(word in notes for word in ("问", "答", "判据")):
        raise ValueError(
            "Inspect session B. Expected an interview with a draft rubric."
        )
    # Reuse the synthetic expert's reviewed executable rubric. Freeze the
    # matching topics first and record any additions at reveal.
    rules = yaml.safe_load((source / "p2b/criteria.yaml").read_bytes())
    topics = {
        "total": "总额|汇总|总计|合计|total",
        "lodging": "住宿|城市上限|lodging",
        "meal": "餐费|餐补|meal",
        "invoice": "无票|发票|补票|invoice",
        "citations": "引用|条款|cite|clause",
        "group": "分组|按员工|group",
    }
    draft = [r for r in rules if re.search(topics[r["id"]], notes, re.IGNORECASE)]
    (task / "p2b/interview.md").write_text(notes, encoding="utf8")
    save_yaml(task / "p2b/criteria.yaml", draft)
    shutil.copyfile(source / "instruction.md", task / "instruction.md")
    shutil.copytree(source / "p2b/checks", task / "p2b/checks", dirs_exist_ok=True)
    cli("author", "reveal", task)
    save_yaml(task / "p2b/criteria.yaml", rules)
    meta = task / "p2b/task.yaml"
    details = yaml.safe_load(meta.read_bytes())
    details["difficulty_source"] = "domain_judgment"
    save_yaml(meta, details)
    shutil.copytree(source / "p2b/samples", task / "p2b/samples", dirs_exist_ok=True)
    origins = task / "p2b/samples/origins.json"
    if origins.is_file():
        value = json.loads(origins.read_bytes())
        value.setdefault("author_models", []).append(MODELS[0]["model"])
        save(origins, value)
    shutil.copyfile(source / "p2b/fake-judge.json", task / "p2b/fake-judge.json")
    result = cli("pack", "validate", task)
    assert result["scoring_eligible"] and result["criteria_count"] == 6
    save(out / "validation.json", result)
    save(out / "calibration.json", cli("pack", "calibrate", task, "--judge", "fake"))
    print(
        f"Frozen {len(rules)} criteria, {len(draft)} matched prior to reveal",
        flush=True,
    )
    return task


def experiment(out, temp):
    assert len({m["vendor"] for m in MODELS}) == 3
    state = temp / "state"
    state.mkdir()
    os.environ["P2B_HOME"] = str(state)
    vendors = {}
    combos = {}
    for model in MODELS:
        check_server(endpoint(model))
        name = model["model"]
        vendors[name] = vendors["local/" + name] = model["vendor"]
        profile = temp / model["role"]
        profile.mkdir()
        combos[model["role"]] = create_profile(
            model["harness"], profile, model=name, endpoint=endpoint(model)
        )
    save_yaml(state / "vendors.yaml", vendors)
    save(out / "model-sources.json", MODELS)
    save(out / "inventory.json", cli("harness", "list"))
    task = author(out)
    judge = MODELS[2]
    judge_id = ("local/" if judge["harness"] == "opencode" else "") + judge["model"]
    records = out / "runs"
    args = [
        "run",
        task,
        "--combo",
        combos["A"],
        "--combo",
        combos["B"],
        "--interleave",
        "--runs",
        "2",
        "--timeout",
        "300",
        "--budget",
        "1800",
        "--out",
        records,
        "--judge",
        judge["harness"] + ":" + judge_id,
        "--judge-snapshot",
        temp / "judge/snapshot",
    ]
    plan = cli(*args, "--plan")
    save(out / "plan.json", plan)
    result = cli(*args, timeout=1900)
    assert len(result["runs"]) == 4
    report = cli("report", records)
    save(out / "report.json", report)
    md = subprocess.check_output(["p2b", "report", str(records), "--format", "md"])
    (out / "report.md").write_bytes(md)
    assert report["tasks"][0]["ab"]["conclusion"] == "inconclusive"
    coverage = report["tasks"][0]["boundary_coverage"][0]
    assert len(coverage["criteria"]) == 6
    info = []
    for i, attempt in enumerate(result["runs"]):
        model = MODELS[i % 2]
        run = records / attempt["run_id"]
        meta = json.loads((run / "meta.json").read_bytes())
        verdict = json.loads((run / "verdict.json").read_bytes())
        assert meta["data_flow_plan"] == plan["combos"][i % 2]
        assert meta["data_flow_plan"]["provider"].removesuffix("/v1") == endpoint(model)
        assert meta["data_flow_plan"]["grading"]["service"].removesuffix(
            "/v1"
        ) == endpoint(judge)
        assert meta["combo_sha256"] == plan["order"][i]
        assert (
            meta["sequence"] == i + 1
            and meta["phase"] == "ab"
            and meta["canary_intact"]
        )
        assert (
            meta["model_vendor"] == model["vendor"]
            and meta["harness"] == model["harness"]
        )
        assert meta["actual_model"].removeprefix("local/") == model["model"]
        assert verdict["outcome"] in ("pass", "valid_fail", "undecidable")
        assert len(verdict["criteria"]) == 6 and not verdict["errors"]
        assert len(verdict["data_flow_plan"]["requests"]) == 2
        assert verdict["data_flow_plan"]["service"].removesuffix("/v1") == endpoint(
            judge
        )
        deliverable = (run / "artifacts/review.md").read_text(encoding="utf-8").encode()
        sent = {
            "file": "review.md",
            "bytes": len(deliverable),
            "sha256": hashlib.sha256(deliverable).hexdigest(),
        }
        assert all(
            r["artifacts"] == [sent] for r in verdict["data_flow_plan"]["requests"]
        )
        assert verdict["data_flow_plan"]["model_vendor"] == judge["vendor"]
        assert verdict["judge_actual_models"] and all(
            m.removeprefix("local/") == judge["model"]
            for m in verdict["judge_actual_models"]
        )
        entry = {
            k: meta[k]
            for k in (
                "sequence",
                "harness",
                "harness_version",
                "actual_model",
                "model_vendor",
                "canary_intact",
            )
        }
        entry.update(
            judge=verdict["judge_actual_models"],
            outcome=verdict["outcome"],
            critical_failures=verdict["critical_failures"],
            criteria={r["id"]: r["status"] for r in verdict["criteria"]},
        )
        print(json.dumps(entry), flush=True)
        info.append(entry)
    save(out / "totals.json", info)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        experiment(Path(sys.argv[1]), Path(tmp))
