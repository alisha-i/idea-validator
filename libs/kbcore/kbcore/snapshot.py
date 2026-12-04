"""Snapshot of the collected data (Guide §5: "keep a snapshot so the system does not depend on a website being up").

The snapshot stores the RAW records (what the scouts fetched, already sanitised by M5), so importing it
replays the exact same ingestion — cards, merges and chunks are rebuilt deterministically.
"""

from __future__ import annotations

import gzip
import json
import sys
import time
from pathlib import Path
from typing import Any

import asyncpg

from .ingest import IngestStats, ingest_records, store_raw


async def export_raw(pool: asyncpg.Pool, path: Path) -> int:
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT source, kind, external_id, payload, fetched_at FROM raw_items ORDER BY source, kind, id")
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for r in rows:
            payload = json.loads(r["payload"]) if isinstance(r["payload"], str) else r["payload"]
            fh.write(
                json.dumps(
                    {
                        "source": r["source"],
                        "kind": r["kind"],
                        "external_id": r["external_id"],
                        "fetched_at": r["fetched_at"].isoformat(),
                        "payload": payload,
                    }
                )
                + "\n"
            )
    return len(rows)


def read_snapshot(path: Path) -> list[dict[str, Any]]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as fh:  # type: ignore[operator]
        return [json.loads(line) for line in fh if line.strip()]


async def import_snapshot(pool: asyncpg.Pool, path: Path, batch: int = 500) -> IngestStats:
    recs = read_snapshot(path)
    await store_raw(pool, recs)
    total = IngestStats(run_id="snapshot", source="snapshot")
    started = time.monotonic()
    for i in range(0, len(recs), batch):
        s = await ingest_records(pool, recs[i : i + batch], source="snapshot")
        for k in ("seen", "added", "updated", "merged", "skipped", "dropped"):
            setattr(total, k, getattr(total, k) + getattr(s, k))
        done = min(i + batch, len(recs))  # progress on stderr: embedding on a laptop CPU takes minutes
        rate = done / max(time.monotonic() - started, 1e-6)
        print(
            f"  imported {done}/{len(recs)} records ({rate:.0f}/s, about {(len(recs) - done) / rate / 60:.0f} min left)",
            file=sys.stderr,
            flush=True,
        )
    async with pool.acquire() as conn:
        await conn.execute("UPDATE raw_items SET ingested_at = now() WHERE ingested_at IS NULL")
    return total
