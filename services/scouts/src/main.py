"""M4 Scouts — on-demand HTTP API (deep search) and a CLI for the scheduled CronJobs.

POST /scout {"query": "...", "sources": [...], "limit": 30, "ingest_now": true}
python -m src.main --sources hackernews github --limit 600          # CronJob
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import Any

from fastapi import FastAPI, HTTPException
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel, Field
from starlette.responses import Response

from .runner import scout
from .sources import SOURCES

M5_URL = os.environ.get("TOOLS_URL", "http://tools:8000")
KB_URL = os.environ.get("KB_URL", "http://kb:8000")
RECORDS = Counter("scouts_records_total", "Records collected", ["source"])
FAILURES = Counter("scouts_source_failures_total", "Source failures", ["source"])

app = FastAPI(title="M4 Scouts", version="1.0.0")


class ScoutIn(BaseModel):
    query: str | None = Field(default=None, max_length=300)
    sources: list[str] = Field(default_factory=lambda: list(SOURCES))
    limit: int = Field(default=30, ge=1, le=1000)
    ingest_now: bool = True
    run_id: str | None = None


def _count(out: dict[str, Any]) -> None:
    for name, s in out["sources"].items():
        RECORDS.labels(name).inc(s["records"])
        if not s["ok"]:
            FAILURES.labels(name).inc()


@app.post("/scout")
async def run_scout(body: ScoutIn) -> dict[str, Any]:
    unknown = [s for s in body.sources if s not in SOURCES]
    if unknown:
        raise HTTPException(422, f"unknown sources: {unknown}")
    out = await scout(
        body.sources,
        body.query,
        body.limit,
        body.ingest_now,
        M5_URL,
        KB_URL,
        transport=getattr(app.state, "transport", None),
        run_id=body.run_id,
    )
    _count(out)
    return out


@app.get("/sources")
async def sources() -> list[str]:
    return list(SOURCES)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict[str, str]:
    return {"status": "ready"}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def cli(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="scouts")
    ap.add_argument("--sources", nargs="+", default=list(SOURCES))
    ap.add_argument("--query", default=None)
    ap.add_argument("--limit", type=int, default=600)
    ap.add_argument("--ingest-now", action="store_true", help="ingest immediately instead of leaving it to the CronJob")
    a = ap.parse_args(argv)
    out = asyncio.run(scout(a.sources, a.query, a.limit, a.ingest_now, M5_URL, KB_URL))
    print(json.dumps(out, indent=2))
    # exit non-zero only if every source failed (partial success is still useful data)
    return 0 if any(s["ok"] for s in out["sources"].values()) else 1


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
