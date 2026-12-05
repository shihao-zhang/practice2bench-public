"""Check the recorded blind interview for candidate-specific text."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from practice2bench.episode.models import Episode
from practice2bench.harness.records import rows, timestamp

from .blind import _fragments, _strings
from .pack import STATE_FILE, read_state
from .storage import bundled_path, pack_lock, write_json


@dataclass(frozen=True)
class AuditRecord:
    texts: list[str]
    timestamp: datetime | None = None


def _timestamp(value: object) -> datetime | None:
    if isinstance(value, str):
        try:
            stamp = datetime.fromisoformat(value)
        except ValueError:
            return None
        if stamp.tzinfo is not None:
            return stamp
    return None


def _records(body: str, *, jsonl: bool) -> Iterator[AuditRecord]:
    for index, line in enumerate(body.splitlines(), start=1):
        if not line.strip():
            continue
        # Even a plain export can contain lines of JSON-escaped messages.
        try:
            node = json.loads(line)
        except ValueError:
            if jsonl:
                raise ValueError(f"Malformed JSONL record at line {index}") from None
            yield AuditRecord([line])
            continue
        if jsonl and not isinstance(node, dict):
            raise ValueError(f"Expected a JSONL object at line {index}")
        stamp = (
            _timestamp(node.get("timestamp"))
            if jsonl and isinstance(node, dict)
            else None
        )
        yield AuditRecord([line, *_strings(node)], stamp)


def _record_fragments(texts: list[str]) -> set[str]:
    hits: set[str] = set()
    for text in texts:
        hits.update(_fragments(text))
        # Tool calls in a JSONL record can themselves encode arbitrary JSON.
        if text.startswith(("{", "[")):
            try:
                payload = json.loads(text)
            except ValueError:
                continue
            for inner in _strings(payload):
                hits.update(_fragments(inner))
    return hits


def audit_records(
    pack: Path, records: Iterable[AuditRecord], transcript_sha256: str
) -> dict[str, Any]:
    """Shared boundary for plain logs, JSONL and adapter-supplied records."""
    with pack_lock(pack):
        state = read_state(pack)
        cutoff = _timestamp(state.get("revealed_at"))
        markers = set(state["candidate_only_fragments"])
        found: set[str] = set()
        scanned = ignored = undated = 0
        for record in records:
            stamp = record.timestamp
            if stamp is None or stamp.tzinfo is None:
                undated += 1
            elif cutoff is not None and stamp >= cutoff:
                ignored += 1
                continue
            scanned += 1
            found.update(markers.intersection(_record_fragments(record.texts)))
        if not scanned:
            raise ValueError("Transcript has no pre-reveal records to audit")
        result = {
            "status": "contaminated" if found else "clean",
            "transcript_sha256": transcript_sha256,
            "audited_at": datetime.now(UTC).isoformat(),
            "reveal_cutoff": state.get("revealed_at"),
            "scanned_records": scanned,
            "undated_records": undated,
            "ignored_after_reveal": ignored,
            "candidate_fragments": len(markers),
            "matched_fragments": len(found),
        }
        state.setdefault("transcript_audits", []).append(result)
        write_json(bundled_path(pack, STATE_FILE), state)
        if found:
            raise ValueError(
                f"candidate_contamination: {len(found)} candidate-only fragments in blind transcript"
            )
        return result


def _source_rows(data: bytes) -> Iterator[Any]:
    # An exported JSON session is a container. JSONL carries one record per line.
    try:
        obj = json.loads(data)
    except ValueError:
        yield from rows(data)
        return
    if isinstance(obj, dict) and isinstance(obj.get("messages"), list):
        yield {k: v for k, v in obj.items() if k != "messages"}
        yield from obj["messages"]
    else:
        yield obj


def _source_stamp(record: Any) -> datetime | None:
    if isinstance(record, dict):
        for key in ("timestamp", "created_at"):
            if key in record:
                return timestamp(record[key])
        info = record.get("info")
        times = (info if isinstance(info, dict) else record).get("time")
        if isinstance(times, dict):
            return timestamp(times.get("created"))
    return None


def _native_records(data: bytes, episode: Episode) -> Iterator[AuditRecord]:
    # The work Episode intentionally omits reasoning and some metadata. Scan
    # those fields locally, without copying them into the task or audit output.
    normalized: dict[datetime | None, list[str]] = defaultdict(list)
    for event in episode.events:
        normalized[event.ts].extend(_strings(event.model_dump(mode="json")))
    for record in _source_rows(data):
        stamp = _source_stamp(record)
        yield AuditRecord(_strings(record) + normalized.pop(stamp, []), stamp)
    for stamp, texts in normalized.items():
        yield AuditRecord(texts, stamp)


def audit_transcript(
    pack: Path,
    transcript: Path,
    *,
    format: str = "auto",
    harness: str | None = None,
) -> dict[str, Any]:
    if harness:
        from practice2bench.harness.base import CapabilityUnavailable, TraceImporter
        from practice2bench.harness.registry import get_harness

        if format != "auto":
            raise ValueError(
                "Select either a native harness or a plain transcript format"
            )
        adapter = get_harness(harness)
        if not isinstance(adapter, TraceImporter):
            raise CapabilityUnavailable(f"{harness} cannot import a native transcript")
        episode = adapter.import_trace(transcript)
        data = transcript.read_bytes()
        if hashlib.sha256(data).hexdigest() != episode.source.sha256:
            raise ValueError("Transcript changed during import")
        records = _native_records(data, episode)
        return audit_records(pack, records, episode.source.sha256)
    if format not in {"auto", "jsonl", "text"}:
        raise ValueError("Expected auto, jsonl or text transcript format")
    jsonl = format == "jsonl" or (
        format == "auto" and transcript.suffix.lower() == ".jsonl"
    )
    data = transcript.read_bytes()
    return audit_records(
        pack,
        _records(data.decode("utf-8-sig"), jsonl=jsonl),
        hashlib.sha256(data).hexdigest(),
    )
