"""M13 AgenticOps — trace collection, run index, prompt/rubric registry, metrics for Grafana.

POST /trace                 one TraceRecord or a list (internal token)
GET  /runs                  newest runs with steps, agents, models, cost, tokens, errors, verdict
GET  /runs/{run_id}/trace   every record of one run, in order (used by scripts/replay.py)
GET  /registry              versioned prompts and rubrics with content hashes
GET  /health  /ready  /metrics
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import TypeAdapter, ValidationError
from starlette.responses import Response

from contracts import TraceRecord

from . import registry, telemetry
from .store import TraceStore


def _root(levels: int) -> Path:
    parents = Path(__file__).resolve().parents
    return parents[levels] if len(parents) > levels else Path("/")


TRACE_DIR = Path(os.environ.get("TRACE_DIR", _root(3) / ".run" / "traces"))
PROMPTS_DIR = Path(os.environ.get("PROMPTS_DIR", _root(3) / "prompts"))
RUBRIC_DIR = Path(os.environ.get("RUBRIC_DIR", _root(3) / "rubrics"))
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")
_records = TypeAdapter(list[TraceRecord])


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = TraceStore(TRACE_DIR)
    yield


app = FastAPI(title="M13 AgenticOps", version="1.0.0", lifespan=lifespan)


def internal_only(x_internal_token: str | None = Header(default=None)) -> None:
    # Tracers in other services send the shared token; an empty token (local dev) accepts everyone.
    if INTERNAL_TOKEN and x_internal_token != INTERNAL_TOKEN:
        raise HTTPException(401, "internal token required")


@app.post("/trace", dependencies=[Depends(internal_only)])
async def trace(body: dict[str, Any] | list[dict[str, Any]]) -> dict[str, int]:
    try:
        recs = _records.validate_python(body if isinstance(body, list) else [body])
        n = app.state.store.append(recs)
    except (ValidationError, ValueError) as e:
        raise HTTPException(422, f"invalid trace record: {e}") from e
    for r in recs:
        telemetry.observe(r)
    return {"stored": n}


@app.get("/runs")
async def runs(limit: int = 50) -> list[dict[str, Any]]:
    return app.state.store.runs(min(max(limit, 1), 500))


@app.get("/runs/{run_id}/trace")
async def run_trace(run_id: str) -> dict[str, Any]:
    try:
        recs = app.state.store.trace(run_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not recs:
        raise HTTPException(404, "no trace for this run")
    return {
        "run_id": run_id,
        "summary": app.state.store.index[run_id].as_dict() if run_id in app.state.store.index else None,
        "records": [r.model_dump(mode="json") for r in recs],
    }


@app.get("/registry")
async def reg() -> dict[str, Any]:
    return {"prompts": registry.prompts(PROMPTS_DIR), "rubrics": registry.rubrics(RUBRIC_DIR)}


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> Response:
    ok = app.state.store.writable()
    return Response(
        '{"status":"ready"}' if ok else '{"status":"trace volume not writable"}',
        status_code=200 if ok else 503,
        media_type="application/json",
    )


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
