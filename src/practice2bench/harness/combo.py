"""Portable references to an immutable harness snapshot and an explicit model selection."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .registry import get_harness
from .snapshot import canonical, digest, load_manifest
from .vendors import UNPINNED, model_vendor


class Combo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    harness: str = Field(pattern="^[a-z][a-z0-9-]*$")
    snapshot: Path
    snapshot_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    model: str = Field(
        default=UNPINNED, min_length=1, pattern=r"^[^\s\x00-\x1f][^\x00-\x1f]*$"
    )

    @property
    def id(self) -> str:
        return digest(canonical(self.model_dump(mode="json", exclude={"snapshot"})))

    def manifest(self) -> dict[str, Any]:
        info = load_manifest(self.snapshot)
        if (
            info["agent"] != self.harness
            or info["config_sha256"] != self.snapshot_sha256
        ):
            raise ValueError("The combo no longer matches the specified snapshot")
        return info

    @classmethod
    def from_snapshot(
        cls, directory: Path, *, harness: str | None = None, model: str | None = None
    ) -> Combo:
        src = load_manifest(directory)
        if harness is not None and src["agent"] != harness:
            raise ValueError("Harness does not match the snapshot")
        get_harness(src["agent"])
        return cls(
            harness=src["agent"],
            snapshot=directory.resolve(),
            snapshot_sha256=src["config_sha256"],
            model=UNPINNED if model is None else model,
        )

    @classmethod
    def load(cls, filename: Path) -> Combo:
        value = cls.model_validate(yaml.safe_load(filename.read_text(encoding="utf-8")))
        value = value.model_copy(
            update={"snapshot": (filename.resolve().parent / value.snapshot).resolve()}
        )
        value.manifest()
        return value

    def write(self, filename: Path) -> dict[str, Any]:
        if filename.resolve().is_relative_to(self.snapshot):
            raise ValueError("Choose a combo destination outside the snapshot")
        data = self.model_dump(mode="json")
        try:
            data["snapshot"] = Path(
                os.path.relpath(self.snapshot, filename.resolve().parent)
            ).as_posix()
        except ValueError:
            data["snapshot"] = str(self.snapshot)
        text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
        filename.parent.mkdir(parents=True, exist_ok=True)
        with filename.open("x", encoding="utf-8") as f:
            f.write(text)
        return {
            **data,
            "combo_sha256": self.id,
            "model_vendor": model_vendor(self.model),
        }


class TrialIdentity(BaseModel):
    harness: str
    harness_version: str
    combo_sha256: str
    snapshot_sha256: str
    snapshot_manifest: dict[str, Any]
    requested_model: str
    actual_model: str | None
    model_vendor: str | None
    phase: Literal["aa", "ab"]
    sequence: int = Field(ge=1)
    trial: int = Field(ge=1)
    batch_id: str
