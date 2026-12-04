"""M7 Niche & Trend Analyst service.

POST /analyze          re-cluster the knowledge base (also run as a CronJob after ingestion)
GET  /niches           named niches with size, status (rising / flat / saturated), growth, gap count
GET  /niches/{id}      monthly series, gaps with evidence ids, example products
GET  /gaps             gap list (feeds M8 Ideator and M9 Differentiation scorer)
POST /match            niches closest to a text (a profile's interests or an idea)
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from kbcore import create_pool, get_embedder, migrate
from kbcore.normalize import tag_niches, taxonomy
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest
from pydantic import BaseModel, Field
from starlette.responses import Response

from common import LLMClient, load_prompt

from .analysis import analyze

NICHES = Gauge("analyst_niches", "Niches by status", ["status"])


class NameOut(BaseModel):
    name: str = Field(max_length=60)
    description: str = Field(max_length=240)


class MatchIn(BaseModel):
    text: str = Field(min_length=2, max_length=2000)
    k: int = Field(default=5, ge=1, le=20)


def internal_only(x_internal_token: str | None = Header(default=None)) -> None:
    if x_internal_token != os.environ.get("INTERNAL_TOKEN", "change-me-internal"):
        raise HTTPException(403, "internal endpoint")


def make_namer(llm: LLMClient):
    if not llm.available:
        return None
    prompt = load_prompt("niche_namer")

    async def namer(terms: list[str], examples: list[str]) -> tuple[str, str] | None:
        out = await llm.json(
            prompt, NameOut, agent="niche_namer", terms=", ".join(terms), examples="\n".join(f"- {e}" for e in examples)
        )
        return (out.name, out.description) if out else None

    return namer


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "pool"):
        app.state.pool = await create_pool()
        app.state.owns = True
    await migrate(app.state.pool)
    if not hasattr(app.state, "llm"):
        app.state.llm = LLMClient()
    yield
    if getattr(app.state, "owns", False):
        await app.state.pool.close()


app = FastAPI(title="M7 Niche & Trend Analyst", version="1.0.0", lifespan=lifespan)


@app.post("/analyze", dependencies=[Depends(internal_only)])
async def run_analyze(k: int | None = None) -> dict[str, Any]:
    out = await analyze(app.state.pool, k=k, namer=make_namer(app.state.llm))
    for status in ("rising", "flat", "saturated"):
        NICHES.labels(status).set(out["status"].get(status, 0))
    return out


def _series(rows: list[Any]) -> list[dict[str, Any]]:
    return [{"month": r["month"].strftime("%Y-%m"), "launches": r["launches"], "mentions": r["mentions"]} for r in rows]


@app.get("/niches")
async def niches(status: str | None = None, limit: int = 50, interests: str | None = None) -> list[dict[str, Any]]:
    async with app.state.pool.acquire() as c:
        rows = await c.fetch(
            """SELECT n.id, n.name, n.description, n.size, n.status, n.growth, n.trend_slope, n.competition, n.keywords,
                      (SELECT count(*) FROM gaps g WHERE g.niche_id = n.id) AS gaps
               FROM niches n WHERE ($1::text IS NULL OR n.status = $1) ORDER BY n.size DESC LIMIT $2""",
            status,
            limit,
        )
    out = [dict(r) | {"keywords": list(r["keywords"])} for r in rows]
    if interests:
        wanted = {w.strip().lower() for w in interests.split(",") if w.strip()}
        for n in out:
            n["interest_match"] = len(wanted & {k.lower() for k in n["keywords"]} | {w for w in wanted if w in n["name"].lower()})
        out.sort(key=lambda n: (-n["interest_match"], -n["size"]))
    return out


@app.get("/niches/{niche_id}")
async def niche(niche_id: str) -> dict[str, Any]:
    async with app.state.pool.acquire() as c:
        n = await c.fetchrow(
            "SELECT id, name, description, size, status, growth, trend_slope, competition, keywords, "
            "named_by FROM niches WHERE id = $1",
            niche_id,
        )
        if not n:
            raise HTTPException(404, "niche not found")
        series = await c.fetch("SELECT month, launches, mentions FROM niche_stats WHERE niche_id = $1 ORDER BY month", niche_id)
        gaps = await c.fetch(
            "SELECT id, title, evidence_ids, strength, mentions, products FROM gaps WHERE niche_id = $1 "
            "ORDER BY strength DESC",
            niche_id,
        )
        cards = await c.fetch(
            "SELECT id, name, summary, url, signals->'stars' AS stars FROM cards WHERE niche_id = $1 "
            "ORDER BY coalesce((signals->>'stars')::int, 0) DESC LIMIT 8",
            niche_id,
        )
    return dict(n) | {
        "keywords": list(n["keywords"]),
        "series": _series(series),
        "gaps": [dict(g) | {"evidence_ids": list(g["evidence_ids"]), "products": list(g["products"])} for g in gaps],
        "examples": [dict(r) | {"stars": json.loads(r["stars"]) if r["stars"] else None} for r in cards],
    }


@app.get("/gaps")
async def gaps(niche_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
    async with app.state.pool.acquire() as c:
        rows = await c.fetch(
            """SELECT g.id, g.niche_id, n.name AS niche, g.title, g.evidence_ids, g.strength, g.mentions, g.products
               FROM gaps g JOIN niches n ON n.id = g.niche_id WHERE ($1::text IS NULL OR g.niche_id = $1)
               ORDER BY g.strength DESC LIMIT $2""",
            niche_id,
            limit,
        )
    return [dict(r) | {"evidence_ids": list(r["evidence_ids"]), "products": list(r["products"])} for r in rows]


@app.post("/match")
async def match(body: MatchIn) -> list[dict[str, Any]]:
    """Closest niches to a text. Short wishes such as "edtech" carry almost no signal for an embedding,
    so the score also uses the taxonomy: share of the niche's cards tagged with the tags the text implies
    (found on Day 3 with real data — "edtech" matched finance niches on centroid similarity alone)."""
    tags = tag_niches(body.text) or [t for t in taxonomy() if t in body.text.lower()]
    expanded = body.text + " " + " ".join(w for t in tags for w in taxonomy().get(t, [])[:12])
    embedder = get_embedder()
    vec = embedder.embed([expanded])[0]
    words = set(re.findall(r"[a-z0-9]+", expanded.lower()))
    async with app.state.pool.acquire() as c:
        kb_embedder = await c.fetchval("SELECT embedder FROM chunks LIMIT 1")
        rows = await c.fetch(
            "SELECT n.id, n.name, n.status, n.size, n.growth, n.keywords, 1 - (n.centroid <=> $1) AS similarity, "
            "COALESCE(AVG(CASE WHEN c.niche_tags && $2::text[] THEN 1.0 ELSE 0.0 END), 0) AS tag_share "
            "FROM niches n LEFT JOIN cards c ON c.niche_id = n.id WHERE n.centroid IS NOT NULL "
            "GROUP BY n.id",
            vec,
            tags or ["__none__"],
        )
    # vectors are only comparable when this service embeds with the same model the KB was built with
    # (e.g. kb built with bge, this pod without the model → hash): then rely on tags + niche keywords only
    same_space = kb_embedder is None or kb_embedder == embedder.name
    scored = []
    for r in rows:
        sim = float(r["similarity"]) if same_space else 0.0
        kw = len(words & set(r["keywords"] or [])) / max(len(r["keywords"] or []), 1)
        scored.append(
            {k: r[k] for k in ("id", "name", "status", "size", "growth")}
            | {"similarity": round(sim, 3), "tag_share": round(float(r["tag_share"]), 3), "keyword_overlap": round(kw, 3),
               "score": round(sim + float(r["tag_share"]) + kw, 3), "tags": tags}
        )
    scored.sort(key=lambda r: -r["score"])
    return scored[: body.k]


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict[str, str]:
    async with app.state.pool.acquire() as c:
        await c.fetchval("SELECT 1")
    return {"status": "ready"}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


async def _cli() -> None:
    pool = await create_pool()
    try:
        await migrate(pool)
        out = await analyze(pool, namer=make_namer(LLMClient()))
        print(json.dumps(out, indent=2))
    finally:
        await pool.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["analyze"]:
        asyncio.run(_cli())
