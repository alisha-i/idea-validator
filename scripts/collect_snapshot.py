#!/usr/bin/env python3
"""Collect real data into the snapshot WITHOUT a cluster, with the same controls as production.

It mounts the real M5 Tool Layer app in-process (allow-list, robots.txt, rate limits, sanitiser, credentials)
and runs the real M4 connectors against it; records are appended to data/snapshot/raw.jsonl.gz.

    pip install -r services/tools/requirements.txt fakeredis==2.26.2
    python scripts/collect_snapshot.py --sources github hackernews reddit --limit 800

Then load it:  python -m ingestion import data/snapshot/raw.jsonl.gz   (or `make ingest`)
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "snapshot" / "raw.jsonl.gz"


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Read KEY=VALUE lines from .env (never committed) so keys work the same on Windows PowerShell and bash.
    Values already set in the environment win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            if value.strip():
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _load(alias: str, path: Path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(alias, path / "__init__.py", submodule_search_locations=[str(path)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    spec.loader.exec_module(mod)
    return mod


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", nargs="+", default=["github", "hackernews", "reddit", "producthunt"])
    ap.add_argument("--limit", type=int, default=800, help="max records per source")
    ap.add_argument("--query", default=None)
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    load_dotenv()

    import fakeredis.aioredis
    import httpx

    _load("tools_src", ROOT / "services" / "tools" / "src")
    _load("scouts_src", ROOT / "services" / "scouts" / "src")
    from scouts_src.runner import collect  # type: ignore
    from scouts_src.sources import M5  # type: ignore
    from tools_src.main import app as m5_app  # type: ignore

    m5_app.state.redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    m5_app.state.transport = None  # real internet, through M5's own controls
    existing: dict[tuple[str, str, str], dict] = {}
    if a.out.exists():
        with gzip.open(a.out, "rt", encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                existing[(r["source"], r["kind"], r["external_id"])] = r

    async with m5_app.router.lifespan_context(m5_app):
        m5 = M5("http://m5", transport=httpx.ASGITransport(app=m5_app), run_id="snapshot")
        results = await collect(a.sources, a.query, a.limit, m5)

    added = 0
    for res in results:
        for r in res.records:
            key = (r["source"], r["kind"], r["external_id"])
            added += key not in existing
            existing[key] = r
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(a.out, "wt", encoding="utf-8") as fh:
        for r in existing.values():
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    summary = {r.source: {"ok": r.ok, "records": len(r.records), "requests": r.requests, "error": r.error} for r in results}
    print(
        json.dumps(
            {
                "sources": summary,
                "new_records": added,
                "total_in_snapshot": len(existing),
                "m5_requests": m5.calls,
                "injections_removed": m5.injections,
                "out": str(a.out),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
