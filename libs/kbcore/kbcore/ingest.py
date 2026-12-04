"""M6i ingestion: raw scout records → idea cards → chunks → embeddings → index.

Repeatable without duplicates:
  * a card's id is derived from its canonical URL, so the same product is one card;
  * the same product seen on another platform (an HN post linking a GitHub repo) is MERGED: one more
    card_source and one more evidence segment — that is what makes evidence "independent";
  * an unchanged record (same content hash) is skipped; raw_items are marked as ingested.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import asyncpg

from .embed import Embedder, get_embedder
from .normalize import CardDraft, normalize

CHUNK_CHARS = 420
KIND_PRIORITY = {"repo": 3, "launch": 3, "story": 2, "post": 2, "issue": 1}
_SENT = re.compile(r"(?<=[.!?])\s+")


@dataclass
class IngestStats:
    run_id: str
    source: str
    seen: int = 0
    added: int = 0
    updated: int = 0
    merged: int = 0
    skipped: int = 0
    dropped: int = 0
    card_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        d = self.__dict__.copy()
        d["card_ids"] = d["card_ids"][:50]
        return d


def chunk_kinds(segments: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """(record kind, segment index) behind each chunk index — same walk as ``chunk_segments``."""
    kinds: list[tuple[str, int]] = []
    for i, seg in enumerate(segments):
        n = len(chunk_segments([seg]))
        kinds += [(seg.get("kind", ""), i)] * n
    return kinds[:40]


def chunk_segments(segments: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """(text, platform) pairs. Chunk 0 is the card's name + summary; every further segment (one per source
    record) is split on sentence boundaries, so each chunk knows which platform its words came from."""
    chunks: list[tuple[str, str]] = []
    for seg in segments:
        buf = ""
        for sent in _SENT.split(seg["text"]):
            if len(buf) + len(sent) > CHUNK_CHARS and buf:
                chunks.append((buf.strip(), seg["platform"]))
                buf = ""
            buf += sent + " "
        if buf.strip():
            chunks.append((buf.strip(), seg["platform"]))
    return chunks[:40]


async def _write_chunks(
    conn: asyncpg.Connection, card_id: str, segments: list[dict[str, Any]], day: date | None, embedder: Embedder
) -> int:
    pairs = chunk_segments(segments)
    vecs = embedder.embed([t for t, _ in pairs])
    await conn.execute("DELETE FROM chunks WHERE card_id = $1", card_id)
    await conn.executemany(
        "INSERT INTO chunks (chunk_id, card_id, idx, platform, text, embedding, embedder, date) "
        "VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
        [
            (f"{card_id}#c{i}", card_id, i, plat, t, v, embedder.name, day)
            for i, ((t, plat), v) in enumerate(zip(pairs, vecs, strict=False))
        ],
    )
    return len(pairs)


async def upsert_card(conn: asyncpg.Connection, d: CardDraft, embedder: Embedder, stats: IngestStats) -> None:
    cid = d.card_id
    seg: dict[str, Any] = {
        "platform": d.source,
        "external_id": d.external_id,
        "kind": d.kind,
        "text": d.text,
        "hash": d.content_hash,
        "date": d.published_at.isoformat() if d.published_at else None,
        "weight": int(d.signals.get("reactions") or d.signals.get("comments") or d.signals.get("score") or 0),
    }
    row = await conn.fetchrow("SELECT id, content_hash, signals, name, source FROM cards WHERE id = $1", cid)
    if row is None:
        segments = [{"platform": d.source, "external_id": d.external_id, "kind": d.kind, "text": f"{d.name}. {d.summary}"}, seg]
        signals = d.signals | {"segments": segments, "kinds": {d.source: d.kind}}
        await conn.execute(
            """INSERT INTO cards (id, name, summary, problem, customer, niche_tags, stage, source, url, canonical_url,
                                  published_at, text, signals, content_hash)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)""",
            cid,
            d.name,
            d.summary,
            d.problem,
            d.customer,
            d.niche_tags,
            d.stage,
            d.source,
            d.url,
            d.canonical_url,
            d.published_at,
            d.text,
            json.dumps(signals, default=str),
            d.content_hash,
        )
        stats.added += 1
    else:
        signals = json.loads(row["signals"]) if isinstance(row["signals"], str) else dict(row["signals"])
        segments = signals.get("segments", [])
        known = {(s["platform"], s["external_id"]): s.get("hash") for s in segments}
        if known.get((d.source, d.external_id)) == d.content_hash:
            stats.skipped += 1
            await _add_source(conn, cid, d)
            return
        if (d.source, d.external_id) in known:
            segments = [seg if (s["platform"], s["external_id"]) == (d.source, d.external_id) else s for s in segments]
            stats.updated += 1
        else:
            platforms = {s["platform"] for s in segments}
            segments.append(seg)
            if d.source in platforms:
                stats.updated += 1  # more evidence from a platform we already had (e.g. another issue)
            else:
                stats.merged += 1  # same product on a NEW platform → evidence becomes more independent
        kinds = signals.get("kinds", {})
        current = KIND_PRIORITY.get(kinds.get(row["source"], "issue"), 0)
        signals.update({k: v for k, v in d.signals.items() if k not in signals})
        signals["segments"], signals.setdefault("kinds", {})[d.source] = segments, d.kind
        if KIND_PRIORITY.get(d.kind, 0) > current:  # a repo / launch describes the product better than an issue
            segments[0] = {"platform": d.source, "external_id": d.external_id, "kind": d.kind, "text": f"{d.name}. {d.summary}"}
            await conn.execute("UPDATE cards SET name=$2, summary=$3, stage=$4 WHERE id=$1", cid, d.name, d.summary, d.stage)
        await conn.execute(
            """UPDATE cards SET niche_tags = (SELECT array(SELECT DISTINCT unnest(niche_tags || $2::text[]) LIMIT 4)),
                                problem = CASE WHEN problem = '' THEN $3 ELSE problem END,
                                text = left(text || ' ' || $4, 12000), signals = $5, content_hash = $6,
                                fetched_at = current_date, updated_at = now() WHERE id = $1""",
            cid,
            d.niche_tags,
            d.problem,
            d.text,
            json.dumps(signals, default=str),
            d.content_hash,
        )
    await _add_source(conn, cid, d)
    await _write_chunks(conn, cid, segments, d.published_at, embedder)
    stats.card_ids.append(cid)


async def _add_source(conn: asyncpg.Connection, cid: str, d: CardDraft) -> None:
    url = d.signals.get("hn_url") or d.signals.get("permalink") or d.signals.get("ph_url") or d.url
    await conn.execute(
        "INSERT INTO card_sources (card_id, platform, url, external_id) VALUES ($1,$2,$3,$4) " "ON CONFLICT DO NOTHING",
        cid,
        d.source,
        url,
        d.external_id,
    )


async def ingest_records(
    pool: asyncpg.Pool, records: list[dict[str, Any]], source: str = "mixed", embedder: Embedder | None = None
) -> IngestStats:
    """records: [{source, kind, external_id, payload}] — e.g. straight from a scout."""
    embedder = embedder or get_embedder()
    stats = IngestStats(run_id=f"ing_{uuid.uuid4().hex[:10]}", source=source)
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO ingestion_runs (run_id, source) VALUES ($1, $2)", stats.run_id, source)
        # issues last, so the product (repo / launch / story) usually exists first and names the card
        for r in sorted(records, key=lambda r: -KIND_PRIORITY.get(r["kind"], 0)):
            stats.seen += 1
            draft = normalize(r["source"], r["kind"], r["payload"])
            if draft is None:
                stats.dropped += 1
                continue
            async with conn.transaction():
                await upsert_card(conn, draft, embedder, stats)
        await conn.execute(
            """UPDATE ingestion_runs SET finished_at = now(), seen=$2, added=$3, updated=$4, merged=$5, dropped=$6,
               notes=$7 WHERE run_id=$1""",
            stats.run_id,
            stats.seen,
            stats.added,
            stats.updated,
            stats.merged,
            stats.dropped,
            json.dumps({"skipped": stats.skipped, "embedder": embedder.name}),
        )
    return stats


async def store_raw(pool: asyncpg.Pool, records: list[dict[str, Any]]) -> int:
    """Scouts hand raw records to the KB; duplicates (same source/kind/id) refresh the payload."""
    async with pool.acquire() as conn:
        await conn.executemany(
            """INSERT INTO raw_items (source, kind, external_id, payload) VALUES ($1,$2,$3,$4)
               ON CONFLICT (source, kind, external_id) DO UPDATE SET payload = EXCLUDED.payload,
               fetched_at = now(), ingested_at = NULL WHERE raw_items.payload <> EXCLUDED.payload""",
            [(r["source"], r["kind"], str(r["external_id"]), json.dumps(r["payload"], default=str)) for r in records],
        )
    return len(records)


async def ingest_pending(pool: asyncpg.Pool, limit: int = 5000, embedder: Embedder | None = None) -> IngestStats:
    """The CronJob entry point: ingest every raw item not yet ingested."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, source, kind, external_id, payload FROM raw_items " "WHERE ingested_at IS NULL ORDER BY id LIMIT $1",
            limit,
        )
    recs = [
        {
            "source": r["source"],
            "kind": r["kind"],
            "external_id": r["external_id"],
            "payload": json.loads(r["payload"]) if isinstance(r["payload"], str) else r["payload"],
        }
        for r in rows
    ]
    stats = await ingest_records(pool, recs, source="pending", embedder=embedder)
    if rows:
        async with pool.acquire() as conn:
            await conn.execute("UPDATE raw_items SET ingested_at = now() WHERE id = ANY($1::bigint[])", [r["id"] for r in rows])
    return stats
