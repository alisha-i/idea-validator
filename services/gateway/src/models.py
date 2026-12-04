"""SQLAlchemy ORM models — the M2 Postgres schema from Guide §2 (Fig. 1)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .core.db import Base


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def _now() -> datetime:
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: _id("u"))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    hash: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    profile: Mapped[Profile | None] = relationship(back_populates="user", uselist=False)


class Profile(Base):
    __tablename__ = "profiles"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    hours: Mapped[float] = mapped_column(Float, default=10)  # hours per week
    weeks: Mapped[int] = mapped_column(Integer, default=12)
    team: Mapped[int] = mapped_column(Integer, default=1)
    compute: Mapped[str] = mapped_column(String(20), default="laptop")
    goal: Mapped[str] = mapped_column(String(20), default="course_project")
    interests: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)  # bumps on every edit → part of cache keys
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    user: Mapped[User] = relationship(back_populates="profile")


class Idea(Base):
    __tablename__ = "ideas"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: _id("idea"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(20), default="own")  # own | generated
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    versions: Mapped[list[IdeaVersion]] = relationship(back_populates="idea", order_by="IdeaVersion.version",
                                                       cascade="all, delete-orphan")


class IdeaVersion(Base):
    __tablename__ = "idea_versions"
    __table_args__ = (UniqueConstraint("idea_id", "version"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idea_id: Mapped[str] = mapped_column(ForeignKey("ideas.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    change: Mapped[str] = mapped_column(Text, default="")  # what-if change that produced this version
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    idea: Mapped[Idea] = relationship(back_populates="versions")
    verdict: Mapped[VerdictRow | None] = relationship(back_populates="version", uselist=False,
                                                      cascade="all, delete-orphan")


class VerdictRow(Base):
    __tablename__ = "verdicts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("idea_versions.id", ondelete="CASCADE"), unique=True)
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    verdict: Mapped[str] = mapped_column(String(32))
    stability: Mapped[str] = mapped_column(String(16), default="STABLE")
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0)
    payload: Mapped[dict] = mapped_column(JSON)  # full Verdict JSON (gates, weights, sensitivity, what-if…)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    version: Mapped[IdeaVersion] = relationship(back_populates="verdict")
    dimension_scores: Mapped[list[DimensionScoreRow]] = relationship(cascade="all, delete-orphan")


class DimensionScoreRow(Base):
    __tablename__ = "dimension_scores"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    verdict_id: Mapped[int] = mapped_column(ForeignKey("verdicts.id", ondelete="CASCADE"), index=True)
    dimension: Mapped[str] = mapped_column(String(32))
    score: Mapped[float] = mapped_column(Float)
    conf: Mapped[float] = mapped_column(Float)
    evidence: Mapped[list] = mapped_column(JSON, default=list)


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    action: Mapped[str] = mapped_column(String(120))
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    decision: Mapped[str] = mapped_column(String(16))  # approved | declined
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Run(Base):
    """traces_index in the guide: one row per run with status, cost and latency."""

    __tablename__ = "traces_index"
    run_id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: _id("run"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # discover | validate | whatif | challenge
    idea_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="queued")
    cost: Mapped[float] = mapped_column(Float, default=0)
    latency: Mapped[float] = mapped_column(Float, default=0)  # ms
    budget: Mapped[float] = mapped_column(Float, default=0)
    request: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idea_id: Mapped[str] = mapped_column(ForeignKey("ideas.id", ondelete="CASCADE"), index=True)
    turns: Mapped[list] = mapped_column(JSON, default=list)  # [{role, text, ts}]
