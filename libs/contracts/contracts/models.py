"""Data contracts shared by all modules (Guide §2).

Every inter-service message is validated against one of these models.
Field lists follow the guide as a minimum; extra fields are additions, never removals.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .enums import (
    DIMENSION_ORDER,
    Compute,
    Dimension,
    GateStatus,
    Goal,
    RunKind,
    RunStatus,
    Stability,
    TraceKind,
    VerdictLabel,
)


def utcnow() -> datetime:
    return datetime.now(UTC)


class Contract(BaseModel):
    """Base for all contracts: strict about unknown types, tolerant of extra fields."""

    model_config = ConfigDict(extra="allow", populate_by_name=True, use_enum_values=False)


# --------------------------------------------------------------------------- 2.1
class IdeaCard(Contract):
    id: str = Field(pattern=r"^card_[A-Za-z0-9]+$")
    name: str = Field(min_length=1, max_length=300)
    summary: str = Field(default="", max_length=1000)
    problem: str = ""
    customer: str = ""
    niche_tags: list[str] = Field(default_factory=list)
    stage: str = "unknown"
    funding_usd: float | None = None
    source: str
    url: str
    published_at: date | None = None
    fetched_at: date | None = None
    text: str = ""


class StudentProfile(Contract):
    user_id: str
    skills: list[str] = Field(default_factory=list, max_length=50)
    hours_per_week: float = Field(ge=0, le=100)
    weeks_available: int = Field(ge=1, le=104)
    team_size: int = Field(default=1, ge=1, le=20)
    compute: Compute = Compute.LAPTOP
    goal: Goal = Goal.COURSE_PROJECT
    interests: list[str] = Field(default_factory=list, max_length=50)
    profile_version: int = Field(default=1, ge=1)

    @property
    def available_hours(self) -> float:
        """Total person-hours the student (team) can spend on the idea."""
        return self.hours_per_week * self.weeks_available * self.team_size


# --------------------------------------------------------------------------- 2.2
class EvidenceItem(Contract):
    evidence_id: str = Field(pattern=r"^card_[A-Za-z0-9]+#c\d+$")
    card_id: str
    quote: str
    source: str
    url: str
    retrieved_at: datetime = Field(default_factory=utcnow)

    @model_validator(mode="after")
    def _id_matches_card(self) -> EvidenceItem:
        if not self.evidence_id.startswith(self.card_id + "#"):
            raise ValueError("evidence_id must start with card_id")
        return self


class DimensionScore(Contract):
    dimension: Dimension
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)
    features: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""
    rubric_version: str = "unversioned@v0"
    model: str = "unknown"
    abstained: bool = False

    @model_validator(mode="after")
    def _evidence_rule(self) -> DimensionScore:
        # D §4 M9: every score cites evidence ids, otherwise the scorer abstains.
        if not self.abstained and not self.evidence_ids:
            raise ValueError("a non-abstained score must cite at least one evidence id")
        return self


# --------------------------------------------------------------------------- 2.3
class Gates(Contract):
    evidence: GateStatus = GateStatus.SKIPPED
    feasibility: GateStatus = GateStatus.SKIPPED
    risk: GateStatus = GateStatus.SKIPPED
    duplicate: GateStatus = GateStatus.SKIPPED


class Thresholds(Contract):
    T_go: float = 70.0
    T_no: float = 50.0
    floor: float = 1.5


class WhatIfChange(Contract):
    change: str
    dimension: Dimension | None = None
    from_score: float | None = None
    to_score: float | None = None
    delta: float = 0.0
    new_score: float | None = None
    new_verdict: VerdictLabel
    stable: bool = True
    # Machine-readable form so "apply" (U7) can re-run the engine exactly: dimension → new score,
    # and/or fact overrides (e.g. estimated_hours) for gate fixes.
    apply_scores: dict[str, float] = Field(default_factory=dict)
    apply_facts: dict[str, Any] = Field(default_factory=dict)


class SensitivityRun(Contract):
    label: str
    score: float
    verdict: VerdictLabel


class Sensitivity(Contract):
    runs: int = 0
    flipped: int = 0
    flips: list[SensitivityRun] = Field(default_factory=list)


class Verdict(Contract):
    idea_id: str
    version: int = 1
    run_id: str = ""
    verdict: VerdictLabel
    stability: Stability = Stability.STABLE
    score: float | None = None
    confidence: float = 0.0
    gates: Gates = Field(default_factory=Gates)
    gate_reasons: dict[str, str] = Field(default_factory=dict)
    weights: dict[str, float] = Field(default_factory=dict)
    thresholds: Thresholds = Field(default_factory=Thresholds)
    scores: list[DimensionScore] = Field(default_factory=list)
    weakest_dimension: Dimension | None = None
    reason: str = ""
    missing: list[str] = Field(default_factory=list)
    what_would_make_go: list[WhatIfChange] = Field(default_factory=list)
    sensitivity: Sensitivity = Field(default_factory=Sensitivity)
    versions: dict[str, str] = Field(default_factory=dict)


class TraceRecord(Contract):
    run_id: str
    step_id: int = Field(ge=0)
    parent_step: int | None = None
    agent: str
    kind: TraceKind
    tool: str | None = None
    input: Any = None
    output: Any = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    retries: int = 0
    model: str | None = None
    cache_hit: bool = False
    error: str | None = None
    ts: datetime = Field(default_factory=utcnow)


# --------------------------------------------------------------------------- engine I/O
class IdeaFacts(Contract):
    """Facts about an idea computed from evidence (features), used by the gates."""

    n_sources: int = Field(default=0, ge=0)
    n_platforms: int = Field(default=0, ge=0)
    estimated_hours: float = Field(default=0, ge=0)
    risk_blockers: list[str] = Field(default_factory=list)
    duplicate_product: str | None = None
    missing: list[str] = Field(default_factory=list)


class VerdictRequest(Contract):
    idea_id: str
    version: int = 1
    run_id: str = ""
    profile: StudentProfile
    scores: list[DimensionScore]
    facts: IdeaFacts
    accepted_objections: list[Dimension] = Field(default_factory=list)

    @field_validator("scores")
    @classmethod
    def _six_unique(cls, v: list[DimensionScore]) -> list[DimensionScore]:
        dims = [s.dimension for s in v]
        if len(set(dims)) != len(dims):
            raise ValueError("duplicate dimension in scores")
        missing = set(DIMENSION_ORDER) - set(dims)
        if missing:
            raise ValueError(f"missing dimensions: {sorted(d.value for d in missing)}")
        return v


class WhatIfRequest(VerdictRequest):
    """Same as a verdict request; the engine searches for the smallest change to GO."""


# --------------------------------------------------------------------------- runs / events
class RunEvent(Contract):
    run_id: str
    seq: int = 0
    # agent_started | agent_finished | tool_call | llm_call | cost_update | question | approval_required | verdict | error | done
    type: str
    agent: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    ts: datetime = Field(default_factory=utcnow)


class RunInfo(Contract):
    run_id: str
    kind: RunKind
    status: RunStatus
    user_id: str
    idea_id: str | None = None
    cost_usd: float = 0.0
    budget_usd: float = 0.0
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
