"""Create a portable pack and freeze each successful rubric revision."""

from __future__ import annotations

import re
import shutil
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .blind import blind_record, check_blind_inputs
from .deliverables import read_deliverables
from .models import Anchor, Criterion, Task, criteria_schema
from .samples import KINDS as SAMPLE_NAMES
from .samples import sample_summary
from .storage import (
    bundled_path,
    digest,
    fingerprint,
    load_json,
    load_yaml,
    pack_lock,
    sidecar,
    tree,
    write_json,
    write_text,
    write_yaml,
)
from .trust import bind_local_checks, register_origin

STATE_FILE = "p2b/authoring.json"
TASK_FILE = "p2b/task.yaml"
CRITERIA_FILE = "p2b/criteria.yaml"
MATERIALS = "environment/materials"


def read_task(pack: Path) -> Task:
    return Task.model_validate(load_yaml(bundled_path(pack, TASK_FILE)))


def read_criteria(pack: Path) -> list[Criterion]:
    return criteria_schema.validate_python(load_yaml(bundled_path(pack, CRITERIA_FILE)))


def read_state(pack: Path) -> dict[str, Any]:
    state = load_json(bundled_path(pack, STATE_FILE))
    if not isinstance(state, dict) or state.get("format") != 2:
        raise ValueError("Missing or unsupported authoring ledger")
    return state


def _copy_tree(source: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name, path in tree(source):
        dest = bundled_path(target, name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)


class _Material(BaseModel):
    path: str
    sha256: str


class _Manifest(BaseModel):
    files: list[_Material]


def _material_snapshot(source: Path, dest: Path) -> dict[str, str]:
    manifest = _Manifest.model_validate(
        load_json(bundled_path(source, "manifest.json"))
    )
    files = {}
    dest.mkdir(parents=True)
    for entry in manifest.files:
        name = entry.path
        if name in files or name == "manifest.json":
            raise ValueError(f"Duplicate or reserved material name: {name}")
        path = bundled_path(source, name)
        output = bundled_path(dest, name)
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, output)
        actual = digest(output)
        if actual != entry.sha256:
            raise ValueError(f"Material changed since slicing: {name}")
        files[name] = actual
    return files


_TEST_SCRIPT = """#!/bin/sh
set -eu
mkdir -p /logs/verifier
p2b verify "${P2B_TASK_DIR:-/tests/task}" "${P2B_ARTIFACT_DIR:-/app/artifacts}" --judge "${P2B_JUDGE:-fake}" --json > /logs/verifier/verdict.json
python - <<'PY'
import json
from pathlib import Path
logs = Path('/logs/verifier')
verdict = json.loads((logs / 'verdict.json').read_text())
if verdict['outcome'] not in ('pass', 'valid_fail'):
    raise SystemExit(f"Verifier could not score this run: {verdict['outcome']}")
(logs / 'reward.txt').write_text('1' if verdict['outcome'] == 'pass' else '0')
PY
"""


def _initialize(
    source: Path, dest: Path, task_id: str, family: str, noted_at: str | None
) -> Task:
    data = load_yaml(bundled_path(source, "slice.yaml"))
    context = data["context"]
    excerpt = data.get("episode_excerpt", context)
    if any(entry["seq"] >= data["t1"] for entry in excerpt):
        raise ValueError("Episode excerpt must end before t1")
    if any(entry["seq"] >= data["t0"] for entry in context):
        raise ValueError("Frozen conversation must end before t0")
    task = Task.model_validate(
        {
            "id": task_id,
            "family": family,
            "version": 1,
            "test_point": data["test_point"],
            "fidelity": data["fidelity"],
            "answerable_attested": data["answerable_attested"],
            "difficulty_source": "ambiguity",
            "source": {
                "episode_sha256": data["episode_sha256"],
                "t0": data["t0"],
                "t1": data["t1"],
            },
            "usage_history": {},
            "noted_at": noted_at or data["created_at"],
            "first_validated_at": None,
            "scoring_eligible": False,
        }
    )
    materials = _material_snapshot(bundled_path(source, "materials"), dest / MATERIALS)
    # Input fingerprints refer to original bytes, including a source file's CRLF.
    write_text(dest / ".gitattributes", "* -text\n")
    _copy_tree(bundled_path(source, "failed_output"), dest / "p2b/failed_output")
    candidate = bundled_path(source, "final_candidate")
    candidate_hashes = {name: digest(path) for name, path in tree(candidate)}
    user_turns = [event["text"] for event in context if event["kind"] == "user_message"]
    write_text(dest / "instruction.md", (user_turns[-1] if user_turns else "") + "\n")
    write_text(
        dest / "task.toml",
        'schema_version = "1.4"\n\n[metadata]\ncategory = "expert-practice"\n',
    )
    write_text(
        dest / "environment/Dockerfile",
        "FROM python:3.11-slim\nWORKDIR /app\nCOPY materials/ /app/materials/\nRUN mkdir -p /app/artifacts\n",
    )
    (dest / "solution").mkdir()
    for sample in SAMPLE_NAMES:
        (dest / "p2b/samples" / sample).mkdir(parents=True)
    (dest / "p2b/checks").mkdir()
    write_text(dest / "tests/test.sh", _TEST_SCRIPT)
    (dest / "tests/test.sh").chmod(0o755)
    write_text(dest / "p2b/interview.md", "")
    write_yaml(dest / TASK_FILE, task.model_dump(mode="json"))
    write_yaml(dest / CRITERIA_FILE, [])
    write_json(dest / "p2b/episode-excerpt.json", excerpt)
    write_json(dest / "p2b/context.json", context)
    write_json(
        dest / STATE_FILE,
        {
            "format": 2,
            "pack_origin": uuid.uuid4().hex,
            **blind_record(dest, candidate, context, excerpt),
            "source": task.source.model_dump(),
            "fidelity": task.fidelity,
            "answerable_attested": task.answerable_attested,
            "materials": materials,
            "candidate_hashes": candidate_hashes,
            "revealed_at": None,
            "blind_criteria": {},
            "history": {},
            "first_validated_at": None,
            "revision_sha256": None,
        },
    )
    return task


def init_pack(
    slice_dir: Path, pack: Path, task_id: str, family: str, noted_at: str | None = None
) -> dict[str, Any]:
    source = slice_dir.resolve(strict=True)
    pack = pack.absolute()
    if pack.resolve().is_relative_to(source) or source.is_relative_to(pack.resolve()):
        raise ValueError("Place the task and source slice in separate directories")
    pack.parent.mkdir(parents=True, exist_ok=True)
    with pack_lock(pack):
        if pack.exists():
            raise ValueError("Task directory already exists")
        with tempfile.TemporaryDirectory(dir=pack.parent) as staging:
            dest = Path(staging) / "pack"
            dest.mkdir()
            task = _initialize(source, dest, task_id, family, noted_at)
            # Keep the private source location outside the portable task.
            register_origin(pack, read_state(dest)["pack_origin"])
            write_json(sidecar(pack, "source.json"), {"slice": str(source)})
            dest.rename(pack)
    return {"id": task.id, "family": task.family, "task_dir": str(pack)}


def authored_fields(criterion: Criterion) -> str:
    return fingerprint(criterion.model_dump(exclude={"drafted_after_reveal"}))


def _verify_anchor(
    directory: Path, anchor: Anchor, criterion: Criterion, kind: str
) -> None:
    try:
        text = bundled_path(directory, anchor.file).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError(
            f"{criterion.id}: invalid {kind} file {anchor.file!r}"
        ) from exc
    if anchor.quote not in text:
        raise ValueError(f"{criterion.id}: {kind} quote absent from {anchor.file}")


def _rubric(
    pack: Path, state: dict[str, Any]
) -> tuple[list[Criterion], dict[str, Any], dict[str, str]]:
    criteria = read_criteria(pack)
    if not criteria:
        raise ValueError("Draft at least one criterion before freezing a task")
    history = dict(state["history"])
    checks_dir = bundled_path(pack, "p2b/checks")
    check_hashes = (
        {
            name: digest(path)
            for name, path in tree(checks_dir)
            if "__pycache__" not in Path(name).parts
            and not name.endswith((".pyc", ".pyo"))
        }
        if checks_dir.is_dir()
        else {}
    )
    ids: set[str] = set()
    for item in criteria:
        if item.id in ids:
            raise ValueError(f"Duplicate criterion: {item.id}")
        ids.add(item.id)
        old = history.get(item.id)
        modified = state["blind_criteria"].get(item.id) != authored_fields(item)
        item.drafted_after_reveal = state["revealed_at"] is not None and (
            modified or (old is not None and old["after_reveal"])
        )
        if item.drafted_after_reveal and item.basis_available_at_t0 is None:
            raise ValueError(f"{item.id}: set basis_available_at_t0 after reveal")
        _verify_anchor(pack / MATERIALS, item.source_anchor, item, "source_anchor")
        if item.defect_anchor is not None:
            _verify_anchor(
                pack / "p2b/failed_output", item.defect_anchor, item, "defect_anchor"
            )
        if item.check is not None:
            match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*\.py):check", item.check)
            if match is None:
                raise ValueError(f"{item.id}: check must have form module.py:check")
            check = bundled_path(pack, f"p2b/checks/{match[1]}")
            if not check.is_file():
                raise ValueError(f"{item.id}: missing check {item.check}")
        value = fingerprint(item.model_dump(exclude={"version"}))
        if old and (
            item.version < old["version"]
            or (old["content"] != value and item.version == old["version"])
        ):
            raise ValueError(
                f"{item.id}: increment criterion version beyond {old['version']}"
            )
        history[item.id] = {
            "version": item.version,
            "content": value,
            "after_reveal": item.drafted_after_reveal,
        }
    return criteria, history, check_hashes


def _verify_files(pack: Path, state: dict[str, Any]) -> None:
    check_blind_inputs(pack, state)
    materials = {
        name: digest(path) for name, path in tree(bundled_path(pack, MATERIALS))
    }
    if materials != state["materials"]:
        raise ValueError(
            "Material snapshot changed; slice the new evidence into a new pack"
        )
    # Match complete candidate files, wherever they may have been copied.
    candidate_hashes = set(state["candidate_hashes"].values())
    for name, path in tree(pack):
        if state["revealed_at"] is not None and name.startswith(
            ("solution/", "p2b/samples/should_pass/")
        ):
            continue
        if (
            candidate_hashes
            and path.stat().st_size
            and digest(path) in candidate_hashes
        ):
            raise ValueError(
                f"Candidate file outside revealed solution or should_pass: {name}"
            )


def _validate(pack: Path, persist: bool) -> dict[str, Any]:
    state = read_state(pack)
    task = read_task(pack)
    if (
        task.source.model_dump() != state["source"]
        or task.fidelity != state["fidelity"]
        or task.answerable_attested != state["answerable_attested"]
    ):
        raise ValueError(
            "Slice evidence changed; reinitialize from an explicitly attested slice"
        )
    _verify_files(pack, state)
    criteria, history, checks = _rubric(pack, state)
    first = state["first_validated_at"] or datetime.now(UTC).isoformat()
    work_seconds = (datetime.fromisoformat(first) - task.noted_at).total_seconds()
    if work_seconds < 0:
        raise ValueError("noted_at must precede the first successful validation")
    revision = fingerprint(
        {
            "task": task.model_dump(
                mode="json",
                exclude={
                    "usage_history",
                    "scoring_eligible",
                    "noted_at",
                    "first_validated_at",
                    *(["tools"] if task.tools == "none" else []),
                },
            ),
            "instruction": digest(bundled_path(pack, "instruction.md")),
            "context": state["blind_inputs"]["p2b/context.json"],
            "deliverables": read_deliverables(pack),
            "materials": state["materials"],
            "criteria": [c.model_dump() for c in criteria],
            "checks": checks,
        }
    )
    task.first_validated_at = datetime.fromisoformat(first)
    task.scoring_eligible = task.eligible
    task_json = task.model_dump(mode="json")
    samples = sample_summary(pack, task.eligible)
    criteria_json = [c.model_dump(mode="json") for c in criteria]
    if persist:
        write_yaml(pack / CRITERIA_FILE, criteria_json)
        write_yaml(pack / TASK_FILE, task_json)
        state.update(
            history=history, first_validated_at=first, revision_sha256=revision
        )
        write_json(pack / STATE_FILE, state)
        bind_local_checks(pack, state.get("pack_origin"))
    elif (
        state["revision_sha256"] != revision
        or state["first_validated_at"] is None
        or read_task(pack) != task
        or read_criteria(pack) != criteria
    ):
        raise ValueError("Pack has an unfrozen change; run p2b pack validate first")
    return {
        "id": task.id,
        "family": task.family,
        "version": task.version,
        "scoring_eligible": task.eligible,
        "criteria_count": len(criteria),
        "samples": samples,
        "warnings": samples["warnings"],
        "first_validated_at": first,
        "work_seconds": work_seconds,
        "revision_sha256": revision,
    }


def validate_pack(pack: Path, *, persist: bool = True) -> dict[str, Any]:
    pack = pack.resolve(strict=True)
    if persist:
        with pack_lock(pack):
            return _validate(pack, True)
    return _validate(pack, False)
