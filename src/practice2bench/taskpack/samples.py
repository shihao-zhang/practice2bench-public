"""Provenance of the answers used to exercise a rubric."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from practice2bench.harness.vendors import model_vendor

from .models import Digest, Identifier, Model, Nonblank
from .storage import bundled_path, digest, fingerprint, load_json, tree

SAMPLES = "p2b/samples"
ORIGINS = f"{SAMPLES}/origins.json"
SampleKind = Literal["should_pass", "should_fail", "alt_correct", "adjacent"]
KINDS = ("should_pass", "should_fail", "alt_correct", "adjacent")


class SampleSource(Model):
    kind: SampleKind
    origin: Literal["author_agent", "independent_model", "expert_written"] = (
        "author_agent"
    )
    model: Nonblank | None = None
    vendor: Nonblank | None = None
    harness: Nonblank | None = None
    # Optional byte-audit fields are useful for published, independently authored samples.
    artifact_sha256: Digest | None = None
    prompt_sha256: Digest | None = None
    model_sha256: Digest | None = None
    generated_for_revision: Digest | None = None

    @model_validator(mode="after")
    def valid_identity(self) -> Self:
        if self.origin == "independent_model" and (not self.model or not self.vendor):
            raise ValueError("independent_model requires model and vendor")
        known = model_vendor(self.model)
        if known and self.vendor and known != self.vendor.casefold():
            raise ValueError(
                f"{self.model!r} belongs to {known}; check sample provenance"
            )
        return self


class SampleOrigins(Model):
    author_models: list[Nonblank] = Field(default_factory=list)
    # Additional author/editor vendors when the exact historical model is unavailable.
    author_vendors: list[Nonblank] = Field(default_factory=list)
    samples: dict[Identifier, SampleSource] = Field(default_factory=dict)


def sample_digest(directory: Path) -> str:
    return fingerprint({name: digest(path) for name, path in tree(directory)})


def read_origins(task: Path) -> SampleOrigins:
    path = bundled_path(task, ORIGINS)
    data = SampleOrigins.model_validate(load_json(path) if path.exists() else {})
    directory = bundled_path(task, SAMPLES)
    for name in KINDS:
        if name not in data.samples:
            sample = bundled_path(directory, name)
            if sample.is_dir() and any(tree(sample)):
                data.samples[name] = SampleSource.model_validate({"kind": name})
    for name, source in data.samples.items():
        if name in KINDS and source.kind != name:
            raise ValueError(f"Sample {name}: unexpected kind {source.kind}")
        sample = bundled_path(directory, name)
        if not sample.is_dir() or not any(tree(sample)):
            raise ValueError(f"Sample {name} has provenance but no files")
        if source.artifact_sha256 and source.artifact_sha256 != sample_digest(sample):
            raise ValueError(f"Sample {name} differs from its recorded source digest")
    return data


def _independent(source: SampleSource, authors: set[str | None]) -> bool:
    if source.origin == "expert_written":
        return True
    vendor = model_vendor(source.model)
    return (
        source.origin == "independent_model"
        and vendor is not None
        and bool(authors)
        and None not in authors
        and vendor not in authors
    )


def sample_summary(task: Path, scoring_eligible: bool) -> dict[str, Any]:
    origins = read_origins(task)
    authors = {model_vendor(model) for model in origins.author_models}
    authors.update(
        vendor.lower() if vendor.lower() not in {"unknown", "unpinned"} else None
        for vendor in origins.author_vendors
    )
    alternatives = [
        name
        for name, source in origins.samples.items()
        if source.kind == "alt_correct" and _independent(source, authors)
    ]
    return {
        "origins": origins.model_dump(mode="json", exclude_none=True),
        "independent_alternatives": sorted(alternatives),
        "warnings": ["inside_not_independently_tested"]
        if scoring_eligible and not alternatives
        else [],
    }
