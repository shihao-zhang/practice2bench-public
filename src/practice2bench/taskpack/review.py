"""Record a human review against a specific pack revision."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import AwareDatetime

from .models import Digest, Identifier, Model, Nonblank
from .pack import STATE_FILE, read_state, validate_pack
from .storage import bundled_path, fingerprint, load_json, pack_lock, write_json


class Resolution(Model):
    task_id: Identifier
    revision_sha256: Digest
    reviewed_at: AwareDatetime
    note: Nonblank


def _index(task_id: str, revision: str) -> Path:
    # Store an ID-bound resolution locally so existing reports can find it
    # without opening arbitrary task paths from the run records.
    directory = Path(os.environ.get("P2B_HOME", Path.home() / ".p2b"))
    key = fingerprint([task_id, revision])
    return bundled_path(directory, f"task_reviews/{key}.json")


def local_resolution(task_id: str, revision: str) -> Resolution | None:
    path = _index(task_id, revision)
    return Resolution.model_validate(load_json(path)) if path.is_file() else None


def resolve_task(task: Path, note: str) -> dict[str, Any]:
    with pack_lock(task):
        frozen = validate_pack(task, persist=False)
        resolution = Resolution(
            task_id=frozen["id"],
            revision_sha256=frozen["revision_sha256"],
            reviewed_at=datetime.now(UTC),
            note=note.strip(),
        ).model_dump(mode="json")
        state = read_state(task)
        state.setdefault("task_reviews", []).append(resolution)
        write_json(bundled_path(task, STATE_FILE), state)
        write_json(_index(frozen["id"], frozen["revision_sha256"]), resolution)
        return resolution
