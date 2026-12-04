"""Freshness and coverage of the knowledge base (M6 must-have; also feeds the M13 drift report)."""

from __future__ import annotations

from typing import Any

import asyncpg


async def kb_stats(pool: asyncpg.Pool) -> dict[str, Any]:
    async with pool.acquire() as conn:
        total = await conn.fetchval("SELECT count(*) FROM cards")
        chunks = await conn.fetchval("SELECT count(*) FROM chunks")
        by_source = await conn.fetch(
            """SELECT platform, count(DISTINCT card_id) AS cards, max(fetched_at) AS newest,
                      extract(epoch FROM now() - max(fetched_at)) / 86400 AS age_days
               FROM card_sources GROUP BY platform ORDER BY cards DESC"""
        )
        multi = await conn.fetchval(
            "SELECT count(*) FROM (SELECT card_id FROM card_sources GROUP BY card_id HAVING count(DISTINCT platform) > 1) t"
        )
        niches = await conn.fetch("SELECT unnest(niche_tags) AS niche, count(*) AS cards FROM cards GROUP BY 1 ORDER BY 2 DESC")
        untagged = await conn.fetchval("SELECT count(*) FROM cards WHERE cardinality(niche_tags) = 0")
        recent = await conn.fetch(
            "SELECT run_id, source, started_at, finished_at, seen, added, updated, merged, dropped FROM ingestion_runs "
            "ORDER BY started_at DESC LIMIT 10"
        )
        pending = await conn.fetchval("SELECT count(*) FROM raw_items WHERE ingested_at IS NULL")
        embedders = await conn.fetch("SELECT embedder, count(*) AS n FROM chunks GROUP BY embedder")
        months = await conn.fetch(
            "SELECT to_char(date_trunc('month', published_at), 'YYYY-MM') AS month, count(*) AS cards FROM cards "
            "WHERE published_at IS NOT NULL GROUP BY 1 ORDER BY 1 DESC LIMIT 24"
        )
    return {
        "cards": total,
        "chunks": chunks,
        "pending_raw": pending,
        "sources": [
            {
                "platform": r["platform"],
                "cards": r["cards"],
                "newest": r["newest"].isoformat() if r["newest"] else None,
                "age_days": round(float(r["age_days"] or 0), 1),
            }
            for r in by_source
        ],
        "cards_on_multiple_platforms": multi,
        "coverage": {
            "niches": {r["niche"]: r["cards"] for r in niches},
            "tagged_share": round(1 - (untagged / total), 3) if total else 0.0,
        },
        "freshness": {"oldest_source_age_days": max((float(r["age_days"] or 0) for r in by_source), default=None)},
        "by_month": {r["month"]: r["cards"] for r in months},
        "embedders": {r["embedder"]: r["n"] for r in embedders},
        "recent_ingestions": [
            dict(r)
            | {
                "started_at": r["started_at"].isoformat(),
                "finished_at": r["finished_at"].isoformat() if r["finished_at"] else None,
            }
            for r in recent
        ],
    }
