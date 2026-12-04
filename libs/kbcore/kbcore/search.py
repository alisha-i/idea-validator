"""Hybrid search (M6): keyword (Postgres full-text) + vector (pgvector cosine), fused with Reciprocal Rank
Fusion, then reranked. Filters by date, source and niche. Every result carries an evidence id (card#chunk).

Reranker: ``cross`` = cross-encoder/ms-marco-MiniLM-L-6-v2 (production), ``lexical`` = BM25-style
term overlap with a name boost (offline / tests). ``relevance`` is reported on a 0–5 scale.
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from typing import Any, Protocol

import asyncpg

from .embed import Embedder, get_embedder

RRF_K = 60
_WORD = re.compile(r"[a-z0-9]+")
_STOP = set(
    "a an the and or for to of in on with that this is are be by from as at it its your you our we i my "
    "me so but not can will just have has had do does was were been app tool tools platform something "
    "which who what how want need using use".split()
)


@dataclass
class Filters:
    sources: list[str] = field(default_factory=list)
    niches: list[str] = field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None


def terms(q: str) -> list[str]:
    seen: list[str] = []
    for w in _WORD.findall(q.lower()):
        if w not in _STOP and len(w) > 1 and w not in seen:
            seen.append(w)
    return seen[:24]


class Reranker(Protocol):
    name: str

    def score(self, query: str, docs: list[str]) -> list[float]: ...


class LexicalReranker:
    name = "lexical-bm25@v1"

    def score(self, query: str, docs: list[str]) -> list[float]:
        q = terms(query)  # no stemming: tried it, nDCG@10 fell 0.836 → 0.812 on our 24 queries (DDR-005)
        if not q:
            return [0.0] * len(docs)
        toks = [_WORD.findall(d.lower()) for d in docs]
        n = len(docs) or 1
        avg = sum(len(t) for t in toks) / n or 1
        df = {w: sum(1 for t in toks if w in t) for w in q}
        out = []
        for t in toks:
            s = 0.0
            for w in q:
                tf = t.count(w)
                if tf:
                    idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                    s += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(t) / avg))
            coverage = sum(1 for w in q if w in t) / len(q)
            out.append(s * (0.5 + coverage))
        return out


class CrossEncoderReranker:
    name = "ms-marco-MiniLM-L-6-v2"

    def __init__(self) -> None:
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2", device="cpu")

    def score(self, query: str, docs: list[str]) -> list[float]:
        return [float(x) for x in self.model.predict([(query, d) for d in docs])]


@lru_cache(maxsize=2)
def get_reranker(kind: str | None = None) -> Reranker:
    kind = kind or os.environ.get("RERANKER", "lexical")
    if kind == "cross":
        try:
            return CrossEncoderReranker()
        except Exception:
            return LexicalReranker()
    return LexicalReranker()


def _filter_sql(f: Filters, start: int) -> tuple[str, list[Any]]:
    sql: list[str] = []
    args: list[Any] = []
    clauses = [
        (f.sources, "c.platform = ANY(${}::text[])"),
        (f.niches, "k.niche_tags && ${}::text[]"),
        (f.date_from, "coalesce(k.published_at, k.fetched_at) >= ${}"),
        (f.date_to, "coalesce(k.published_at, k.fetched_at) <= ${}"),
    ]
    for value, template in clauses:
        if value:
            sql.append(template.format(start + len(args)))
            args.append(value)
    return (" AND " + " AND ".join(sql)) if sql else "", args


async def hybrid_search(
    pool: asyncpg.Pool,
    query: str,
    k: int = 12,
    filters: Filters | None = None,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    candidates: int = 60,
    per_card: int = 2,
    mode: str = "hybrid_rerank",
) -> dict[str, Any]:
    """mode: keyword | vector | hybrid (RRF only) | hybrid_rerank (default) — the first three exist for the ablation."""
    f = filters or Filters()
    embedder = embedder or get_embedder()
    reranker = reranker or get_reranker()
    qterms = terms(query)
    tsq = " | ".join(qterms) if qterms else ""
    qvec = embedder.embed([query])[0]
    fsql, fargs = _filter_sql(f, 3)
    base = "FROM chunks c JOIN cards k ON k.id = c.card_id"
    async with pool.acquire() as conn:
        kw = (
            await conn.fetch(
                f"""SELECT c.chunk_id, ts_rank_cd(c.tsv, to_tsquery('english', $1)) AS r {base}
                WHERE $1 <> '' AND c.tsv @@ to_tsquery('english', $1) AND $2::int > 0 {fsql}
                ORDER BY r DESC, c.chunk_id LIMIT $2""",
                tsq,
                candidates,
                *fargs,
            )
            if tsq and mode != "vector"
            else []
        )
        vec = (
            await conn.fetch(
                f"""SELECT c.chunk_id, 1 - (c.embedding <=> $1) AS sim {base}
                WHERE $2::int > 0 {fsql} ORDER BY c.embedding <=> $1, c.chunk_id LIMIT $2""",
                qvec,
                candidates,
                *fargs,
            )
            if mode != "keyword"
            else []
        )
        fused: dict[str, float] = {}
        for rank, r in enumerate(kw):
            fused[r["chunk_id"]] = fused.get(r["chunk_id"], 0) + 1 / (RRF_K + rank + 1)
        for rank, r in enumerate(vec):
            fused[r["chunk_id"]] = fused.get(r["chunk_id"], 0) + 1 / (RRF_K + rank + 1)
        top = sorted(fused, key=lambda x: (-fused[x], x))[:candidates]  # chunk id breaks ties → same order every run
        rows = (
            await conn.fetch(
                """SELECT c.chunk_id, c.card_id, c.idx, c.platform, c.text, k.name, k.summary, k.url, k.niche_tags,
                      k.published_at, k.fetched_at, k.signals->'stars' AS stars,
                      (SELECT array_agg(DISTINCT s.platform) FROM card_sources s WHERE s.card_id = k.id) AS platforms,
                      (SELECT s.url FROM card_sources s WHERE s.card_id = k.id AND s.platform = c.platform LIMIT 1) AS src_url
               FROM chunks c JOIN cards k ON k.id = c.card_id WHERE c.chunk_id = ANY($1::text[])""",
                top,
            )
            if top
            else []
        )
    by_id = {r["chunk_id"]: r for r in rows}
    docs = [by_id[c] for c in top if c in by_id]
    texts = [f"{d['name']}. {d['text']}" for d in docs]
    rr = reranker.score(query, texts) if docs and mode == "hybrid_rerank" else []
    # combine reranker (dominant) with the fusion score; normalise to 0–5 "relevance"
    if rr:
        lo, hi = min(rr), max(rr)
        span = (hi - lo) or 1.0
        combined = [
            0.85 * (s - lo) / span + 0.15 * fused[d["chunk_id"]] / max(fused.values()) for s, d in zip(rr, docs, strict=False)
        ]
    else:  # no reranker: rank by fusion score alone
        top_f = max((fused[d["chunk_id"]] for d in docs), default=1.0) or 1.0
        combined = [fused[d["chunk_id"]] / top_f for d in docs]
    order = sorted(range(len(docs)), key=lambda i: (-combined[i], docs[i]["chunk_id"]))
    out: list[dict[str, Any]] = []
    per: dict[str, int] = {}
    for i in order:
        d = docs[i]
        if per.get(d["card_id"], 0) >= per_card:
            continue
        per[d["card_id"]] = per.get(d["card_id"], 0) + 1
        best_raw = max(rr) if rr else 0
        out.append(
            {
                "evidence_id": d["chunk_id"],
                "card_id": d["card_id"],
                "quote": d["text"][:360],
                "source": d["platform"],
                "url": d["src_url"] or d["url"],
                "name": d["name"],
                "summary": d["summary"],
                "niche_tags": list(d["niche_tags"] or []),
                "platforms": list(d["platforms"] or []),
                "published_at": d["published_at"].isoformat() if d["published_at"] else None,
                # 0–5: the best match of a query with real term overlap gets 5; no lexical support at all caps it at 2.5
                "relevance": round((5 if best_raw > 0 or not rr else 2.5) * combined[i], 2),
            }
        )
        if len(out) >= k:
            break
    return {
        "results": out,
        "query": query,
        "n_keyword": len(kw),
        "n_vector": len(vec),
        "embedder": embedder.name,
        "reranker": reranker.name,
    }
