"""M3 Orchestrator service — runs the Discover and Validate workflows."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from starlette.responses import Response

from common import RedisEventSink

from .config import get_settings
from .runner import Runner

RUNS = Counter("orchestrator_runs_total", "Runs started", ["kind"])
APPROVALS = Counter("orchestrator_approvals_total", "Approval decisions", ["decision"])


class RunIn(BaseModel):
    run_id: str
    kind: str = Field(pattern="^(validate|discover|whatif|challenge)$")
    user_id: str
    profile: dict[str, Any]
    budget_usd: float = 0.05
    callback_url: str | None = None
    idea_id: str | None = None
    version: int = 1
    idea_text: str | None = None
    niche: str | None = None
    count: int = 5
    previous_verdict: dict[str, Any] | None = None
    change: dict[str, Any] | None = None
    dimension: str | None = None
    claim: str | None = None


class ApproveIn(BaseModel):
    approve: bool


class AnswerIn(BaseModel):
    question_id: str
    answer: str


def internal_only(x_internal_token: str | None = Header(default=None)) -> None:
    if x_internal_token != get_settings().internal_token:
        raise HTTPException(403, "internal endpoint")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "runner"):
        app.state.redis = Redis.from_url(get_settings().redis_url, decode_responses=True)
        app.state.runner = Runner(RedisEventSink(app.state.redis))
    yield


app = FastAPI(title="M3 Orchestrator", version="1.0.0", lifespan=lifespan)


def runner() -> Runner:
    return app.state.runner


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict[str, str]:
    r = getattr(app.state, "redis", None)
    if r is not None:
        await r.ping()
    return {"status": "ready"}


@app.post("/runs", status_code=202, dependencies=[Depends(internal_only)])
async def start_run(body: RunIn) -> dict[str, Any]:
    if body.kind in ("validate", "whatif", "challenge") and not body.idea_text:
        raise HTTPException(422, "idea_text is required")
    payload = body.model_dump()
    if body.change is None:
        payload.pop("change")
    ar = runner().start(payload)
    RUNS.labels(body.kind).inc()
    return {"run_id": ar.run_id, "status": ar.status}


@app.get("/runs/{run_id}", dependencies=[Depends(internal_only)])
async def get_run(run_id: str) -> dict[str, Any]:
    ar = runner().runs.get(run_id)
    if not ar:
        raise HTTPException(404, "unknown run")
    return {
        "run_id": run_id,
        "status": ar.status,
        "waiting_for": ar.control.waiting_for,
        "path": ar.ctx.path if ar.ctx else [],
        "budget": ar.ctx.budget.snapshot() if ar.ctx else None,
    }


@app.post("/runs/{run_id}/approve", dependencies=[Depends(internal_only)])
async def approve(run_id: str, body: ApproveIn) -> dict[str, Any]:
    ar = runner().runs.get(run_id)
    if not ar or not ar.control.approve(body.approve):
        raise HTTPException(409, "run is not waiting for an approval")
    APPROVALS.labels("approved" if body.approve else "declined").inc()
    return {"ok": True}


@app.post("/runs/{run_id}/answer", dependencies=[Depends(internal_only)])
async def answer(run_id: str, body: AnswerIn) -> dict[str, Any]:
    ar = runner().runs.get(run_id)
    if not ar or not ar.control.answer(body.question_id, body.answer):
        raise HTTPException(409, "run is not waiting for that answer")
    return {"ok": True}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
