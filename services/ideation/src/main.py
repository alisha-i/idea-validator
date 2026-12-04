"""M8 Idea Generator agents — Ideator, Gap Analyst, Skeptic (the orchestrator runs the debate loop, ≤ 3 rounds).

Each endpoint returns the agent output plus ``by`` (llm | baseline), the cost and tokens spent, so the
orchestrator can charge the run's budget and show the work live.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel, Field
from starlette.responses import Response

from common import Budget, LLMClient, Tracer

from .agents import analyse_gaps, ideate, object_to

CALLS = Counter("ideation_calls_total", "Agent calls", ["agent", "by"])


class Common(BaseModel):
    run_id: str = "adhoc"
    budget_usd: float = Field(default=0.05, ge=0, le=5)


class IdeateIn(Common):
    profile: dict[str, Any]
    niches: list[dict[str, Any]] = Field(default_factory=list)
    gaps: list[dict[str, Any]]
    existing: list[str] = Field(default_factory=list)
    already: list[str] = Field(default_factory=list)
    dropped: list[dict[str, Any]] = Field(default_factory=list)
    count: int = Field(default=5, ge=1, le=10)


class GapIn(Common):
    ideas: list[dict[str, Any]]
    evidence: list[dict[str, Any]]


class SkepticIn(Common):
    ideas: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    profile: dict[str, Any]


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "llm"):
        app.state.llm = LLMClient()
    yield


app = FastAPI(title="M8 Idea Generator agents", version="1.0.0", lifespan=lifespan)


def ctx(body: Common) -> tuple[Tracer, Budget]:
    return Tracer(body.run_id, None, agentops_url=os.environ.get("AGENTOPS_URL", "")), Budget(max_cost_usd=body.budget_usd)


def spend(budget: Budget, tracer: Tracer) -> dict[str, Any]:
    return {
        "cost_usd": round(budget.cost_usd, 6),
        "tokens": budget.tokens,
        "calls": [{"agent": r.agent, "prompt": r.tool, "model": r.model, "error": r.error} for r in tracer.records],
    }


@app.post("/ideate")
async def run_ideate(body: IdeateIn) -> dict[str, Any]:
    tracer, budget = ctx(body)
    ideas, by = await ideate(
        app.state.llm,
        profile=body.profile,
        niches=body.niches,
        gaps=body.gaps,
        existing=body.existing,
        already=body.already,
        dropped=body.dropped,
        count=body.count,
        tracer=tracer,
        budget=budget,
    )
    CALLS.labels("ideator", by).inc()
    await tracer.flush()
    return {"ideas": [i.model_dump() for i in ideas], "by": by, **spend(budget, tracer)}


@app.post("/gap-analyst")
async def run_gaps(body: GapIn) -> dict[str, Any]:
    tracer, budget = ctx(body)
    links, by = await analyse_gaps(app.state.llm, ideas=body.ideas, evidence=body.evidence, tracer=tracer, budget=budget)
    CALLS.labels("gap_analyst", by).inc()
    return {"links": [lk.model_dump() for lk in links], "by": by, **spend(budget, tracer)}


@app.post("/skeptic")
async def run_skeptic(body: SkepticIn) -> dict[str, Any]:
    tracer, budget = ctx(body)
    obs, by = await object_to(
        app.state.llm, ideas=body.ideas, evidence=body.evidence, profile=body.profile, tracer=tracer, budget=budget
    )
    CALLS.labels("skeptic", by).inc()
    return {"objections": [o.model_dump() for o in obs], "by": by, **spend(budget, tracer)}


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict[str, Any]:
    return {"status": "ready", "llm": app.state.llm.available, "model": app.state.llm.name}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
