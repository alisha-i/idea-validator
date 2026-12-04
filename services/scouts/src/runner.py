"""Run several sources in parallel, isolate failures, hand the records to the KB."""

from __future__ import annotations

import asyncio
import os
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
import yaml

from .sources import M5, SOURCES, SourceResult


def _repo_root(levels: int) -> Path:
    """Repo root when running from a checkout; "/" inside the slim images, where the Dockerfile copies config,
    rubrics and prompts to /config, /rubrics and /prompts (/app/src/main.py has too few parents — Day 3b crash)."""
    parents = Path(__file__).resolve().parents
    return parents[levels] if len(parents) > levels else Path("/")


DEFAULT_CFG = _repo_root(3) / "config" / "scouts.yaml"


@lru_cache(maxsize=1)
def scouts_config() -> dict[str, Any]:
    path = Path(os.environ.get("SCOUTS_CONFIG", DEFAULT_CFG))
    return yaml.safe_load(path.read_text(encoding="utf-8"))


async def collect(sources: list[str], query: str | None, limit: int, m5: M5) -> list[SourceResult]:
    cfg = scouts_config()

    async def one(name: str) -> SourceResult:
        src = SOURCES.get(name)
        if src is None:
            return SourceResult(name, error="unknown source")
        try:
            return await src.collect(m5, cfg.get(name, {}), query, limit)
        except Exception as e:  # a broken connector must not stop the others
            return SourceResult(name, error=f"{type(e).__name__}: {e}")

    return list(await asyncio.gather(*(one(s) for s in sources)))


async def deliver(
    kb_url: str, records: list[dict[str, Any]], ingest_now: bool, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    if not records:
        return {"stored": 0}
    out: dict[str, Any] = {"stored": 0, "ingest": {"added": 0, "merged": 0, "updated": 0, "dropped": 0}}
    headers = {"X-Internal-Token": os.environ.get("INTERNAL_TOKEN", "change-me-internal")}
    async with httpx.AsyncClient(timeout=300, transport=transport) as c:
        for i in range(0, len(records), 500):
            r = await c.post(
                f"{kb_url.rstrip('/')}/raw", json={"records": records[i : i + 500], "ingest_now": ingest_now}, headers=headers
            )
            r.raise_for_status()
            body = r.json()
            out["stored"] += body.get("stored", 0)
            for k in out["ingest"]:
                out["ingest"][k] += body.get("ingest", {}).get(k, 0)
    return out


async def scout(
    sources: list[str],
    query: str | None,
    limit: int,
    ingest_now: bool,
    m5_url: str,
    kb_url: str,
    transport: httpx.AsyncBaseTransport | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    m5 = M5(m5_url, transport=transport, run_id=run_id)
    results = await collect(sources, query, limit, m5)
    records = [r for res in results for r in res.records]
    delivered = await deliver(kb_url, records, ingest_now, transport)
    return {
        "query": query,
        "records": len(records),
        "requests": m5.calls,
        "injections_removed": m5.injections,
        "sources": {r.source: {"ok": r.ok, "records": len(r.records), "requests": r.requests, "error": r.error} for r in results},
        "kb": delivered,
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }
