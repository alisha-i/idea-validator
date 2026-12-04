"""M6 Knowledge Base service — hybrid search over idea cards, the source of every piece of evidence.

POST /search            hybrid search (keyword + vector, RRF, rerank) with filters; cached in Redis by a key that
                        includes the KB data version, embedder and reranker, so new data or models never serve stale hits
POST /raw               scouts hand over raw records (optionally ingest them right away — used by deep search)
POST /ingest/pending    ingest everything not yet ingested (the M6i CronJob calls the same code)
GET  /cards/{id}        a card with its sources and chunks
GET  /stats             freshness + coverage
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from contextlib import asynccontextmanager
from datetime import date
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from kbcore import Filters, create_pool, get_embedder, hybrid_search, ingest_pending, ingest_records, kb_stats, migrate, store_raw
from kbcore.search import get_reranker
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from starlette.responses import Response

SEARCHES = Counter("kb_search_total", "Searches", ["cache"])
SEARCH_LAT = Histogram("kb_search_seconds", "Search latency")
INGESTED = Counter("kb_ingested_cards_total", "Cards added or updated", ["kind"])
CACHE_TTL = int(os.environ.get("KB_CACHE_TTL_S", "3600"))


class FiltersIn(BaseModel):
    sources: list[str] = Field(default_factory=list)
    niches: list[str] = Field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None


class SearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    k: int = Field(default=12, ge=1, le=50)
    filters: FiltersIn = Field(default_factory=FiltersIn)
    per_card: int = Field(default=2, ge=1, le=5)
    deep: bool = False


class RawRecord(BaseModel):
    source: str = Field(pattern="^(hackernews|github|reddit|producthunt)$")
    kind: str = Field(pattern="^(story|repo|issue|post|launch)$")
    external_id: str
    payload: dict[str, Any]


class RawIn(BaseModel):
    records: list[RawRecord] = Field(max_length=2000)
    ingest_now: bool = False


def internal_only(x_internal_token: str | None = Header(default=None)) -> None:
    token = os.environ.get("INTERNAL_TOKEN", "change-me-internal")
    if x_internal_token != token:
        raise HTTPException(403, "internal endpoint")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "pool"):
        app.state.pool = await create_pool()
        app.state.owns_pool = True
    await migrate(app.state.pool)
    if not hasattr(app.state, "redis"):
        app.state.redis = Redis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/2"), decode_responses=True)
    app.state.embedder, app.state.reranker = get_embedder(), get_reranker()
    yield
    if getattr(app.state, "owns_pool", False):
        await app.state.pool.close()


app = FastAPI(title="M6 Knowledge Base", version="1.0.0", lifespan=lifespan)


async def data_version() -> str:
    async with app.state.pool.acquire() as c:
        v = await c.fetchval("SELECT coalesce(max(finished_at)::text, 'empty') FROM ingestion_runs")
    return v


@app.post("/search")
async def search(body: SearchIn) -> dict[str, Any]:
    t0 = time.perf_counter()
    version = await data_version()
    raw_key = json.dumps(body.model_dump(mode="json"), sort_keys=True) + version
    key = f"kb:search:{hashlib.sha256(raw_key.encode()).hexdigest()[:24]}:{app.state.embedder.name}:{app.state.reranker.name}"
    hit = await app.state.redis.get(key)
    if hit:
        SEARCHES.labels("hit").inc()
        return json.loads(hit) | {"cache_hit": True}
    f = Filters(**body.filters.model_dump())
    res = await hybrid_search(
        app.state.pool,
        body.query,
        k=body.k,
        filters=f,
        embedder=app.state.embedder,
        reranker=app.state.reranker,
        per_card=body.per_card,
    )
    res |= {"cache_hit": False, "data_version": version, "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
    await app.state.redis.set(key, json.dumps(res, default=str), ex=CACHE_TTL)
    SEARCHES.labels("miss").inc()
    SEARCH_LAT.observe(time.perf_counter() - t0)
    return res


@app.post("/raw", dependencies=[Depends(internal_only)])
async def raw(body: RawIn) -> dict[str, Any]:
    recs = [r.model_dump() for r in body.records]
    stored = await store_raw(app.state.pool, recs)
    out: dict[str, Any] = {"stored": stored}
    if body.ingest_now and recs:
        s = await ingest_records(app.state.pool, recs, source="on_demand", embedder=app.state.embedder)
        async with app.state.pool.acquire() as c:
            await c.execute(
                "UPDATE raw_items SET ingested_at = now() WHERE (source, kind, external_id) IN "
                "(SELECT * FROM unnest($1::text[], $2::text[], $3::text[]))",
                [r["source"] for r in recs],
                [r["kind"] for r in recs],
                [r["external_id"] for r in recs],
            )
        INGESTED.labels("added").inc(s.added)
        INGESTED.labels("merged").inc(s.merged)
        out["ingest"] = s.as_dict()
    return out


@app.post("/ingest/pending", dependencies=[Depends(internal_only)])
async def pending() -> dict[str, Any]:
    s = await ingest_pending(app.state.pool, embedder=app.state.embedder)
    INGESTED.labels("added").inc(s.added)
    return s.as_dict()


@app.get("/cards/{card_id}")
async def card(card_id: str) -> dict[str, Any]:
    async with app.state.pool.acquire() as c:
        row = await c.fetchrow(
            "SELECT id, name, summary, problem, niche_tags, stage, source, url, published_at, "
            "fetched_at FROM cards WHERE id = $1",
            card_id,
        )
        if not row:
            raise HTTPException(404, "card not found")
        srcs = await c.fetch("SELECT platform, url, external_id, fetched_at FROM card_sources WHERE card_id = $1", card_id)
        chunks = await c.fetch("SELECT chunk_id, platform, text FROM chunks WHERE card_id = $1 ORDER BY idx", card_id)
    return {
        **{k: (v.isoformat() if isinstance(v, date) else v) for k, v in dict(row).items()},
        "niche_tags": list(row["niche_tags"]),
        "sources": [dict(s) | {"fetched_at": s["fetched_at"].isoformat()} for s in srcs],
        "chunks": [dict(ch) for ch in chunks],
    }


@app.get("/stats")
async def stats() -> dict[str, Any]:
    return await kb_stats(app.state.pool) | {"embedder": app.state.embedder.name, "reranker": app.state.reranker.name}


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict[str, str]:
    async with app.state.pool.acquire() as c:
        await c.fetchval("SELECT 1")
    await app.state.redis.ping()
    return {"status": "ready"}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
