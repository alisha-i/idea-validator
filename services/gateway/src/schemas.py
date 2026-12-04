"""Request / response models of the public API (input validation happens here)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field, field_validator

from contracts import Compute, Dimension, Goal


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(default="", max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: str
    email: str
    name: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


def _clean_tags(v: list[str]) -> list[str]:
    out: list[str] = []
    for t in v:
        t = t.strip().lower()[:40]
        if t and t not in out:
            out.append(t)
    return out


class ProfileIn(BaseModel):
    skills: list[str] = Field(default_factory=list, max_length=50)
    hours_per_week: float = Field(ge=1, le=80)
    weeks_available: int = Field(ge=1, le=104)
    team_size: int = Field(default=1, ge=1, le=20)
    compute: Compute = Compute.LAPTOP
    goal: Goal = Goal.COURSE_PROJECT
    interests: list[str] = Field(default_factory=list, max_length=50)

    _skills = field_validator("skills", "interests")(lambda cls, v: _clean_tags(v))


class ProfileOut(ProfileIn):
    user_id: str
    profile_version: int
    available_hours: float
    complete: bool = True


class ValidateIn(BaseModel):
    idea: str = Field(min_length=15, max_length=4000, description="Describe the idea in a few sentences")
    title: str | None = Field(default=None, max_length=300)
    idea_id: str | None = None  # re-validate an existing idea (new version)
    budget_usd: float | None = Field(default=None, ge=0, le=5)

    @field_validator("idea")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 15:
            raise ValueError("idea is too short")
        return v


class DiscoverIn(BaseModel):
    niche: str | None = Field(default=None, max_length=120)
    count: int = Field(default=5, ge=1, le=10)
    budget_usd: float | None = Field(default=None, ge=0, le=5)


class RunOut(BaseModel):
    run_id: str
    kind: str
    status: str
    idea_id: str | None = None
    cost_usd: float = 0
    budget_usd: float = 0
    latency_ms: float = 0
    cache_hit: bool = False
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime | None = None


class AnswerIn(BaseModel):
    question_id: str = Field(max_length=64)
    answer: str = Field(min_length=1, max_length=1000)


class ApproveIn(BaseModel):
    approve: bool


class ChallengeIn(BaseModel):
    dimension: Dimension
    claim: str = Field(min_length=3, max_length=1000)
    version: int | None = None


class WhatIfIn(BaseModel):
    change_index: int = Field(ge=0, le=10)
    version: int | None = None


class IdeaSummary(BaseModel):
    id: str
    title: str
    source: str
    created_at: datetime
    latest_version: int
    verdict: str | None = None
    stability: str | None = None
    score: float | None = None


class IdeaVersionOut(BaseModel):
    version: int
    text: str
    change: str
    created_at: datetime
    verdict: dict[str, Any] | None = None


class RunResultIn(BaseModel):
    """Internal: orchestrator → gateway when a run finishes."""

    status: str
    cost_usd: float = 0
    latency_ms: float = 0
    result: dict[str, Any] | None = None
    error: str | None = None
