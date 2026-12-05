"""Portable task and rubric schemas."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    TypeAdapter,
    model_validator,
)

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")]
Nonblank = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
PositiveVersion = Annotated[StrictInt, Field(ge=1)]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Availability = Literal["yes", "no", "unknown"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Model):
    episode_sha256: Digest
    t0: Annotated[StrictInt, Field(ge=0)]
    t1: Annotated[StrictInt, Field(ge=0)]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.t0 > self.t1:
            raise ValueError("t0 must precede t1")
        return self


class UsageHistory(Model):
    disclosed_to: list[str] = Field(default_factory=list)
    purposes: list[str] = Field(default_factory=list)
    used_for_training_or_tuning: bool | None = None
    exclusive_until: AwareDatetime | None = None
    licensed_to: list[str] = Field(default_factory=list)


class Task(Model):
    tools: Literal["none", "sandboxed"] = "none"
    id: Identifier
    family: Identifier
    version: PositiveVersion
    test_point: Literal["first_decision", "full_delivery"]
    fidelity: Literal["full", "partial"]
    answerable_attested: StrictBool
    difficulty_source: Literal[
        "domain_judgment", "ambiguity", "trap", "missing_material"
    ]
    source: Source
    usage_history: UsageHistory
    noted_at: AwareDatetime
    first_validated_at: AwareDatetime | None
    scoring_eligible: StrictBool

    @property
    def eligible(self) -> bool:
        return (
            self.fidelity == "full"
            and self.answerable_attested
            and self.difficulty_source == "domain_judgment"
        )


class Anchor(Model):
    file: Nonblank
    quote: Nonblank


class Criterion(Model):
    id: Identifier
    statement: Nonblank
    basis: Literal["hard_constraint", "org_convention", "personal_preference"]
    source_anchor: Anchor
    defect_anchor: Anchor | None
    method: Literal["deterministic", "judged"]
    check: str | None
    weight: StrictInt
    clarifiable: StrictBool
    version: PositiveVersion
    validated: StrictBool
    drafted_after_reveal: StrictBool = False
    basis_available_at_t0: Availability | None = None

    @model_validator(mode="after")
    def check_method(self) -> Self:
        if self.method == "deterministic" and not self.check:
            raise ValueError(f"{self.id}: deterministic criterion requires a check")
        if self.method == "judged" and self.check is not None:
            raise ValueError(f"{self.id}: judged criterion must set check to null")
        return self


criteria_schema = TypeAdapter(list[Criterion])
