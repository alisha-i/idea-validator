"""Drift report (Guide §7.5) — run after each ingestion (CronJob) and nightly.

  * data freshness   — newest fetch, share of evidence fetched in the last 30 days;
  * niche coverage   — cards per platform and per niche status, change since the previous report;
  * verdict shift    — verdict distribution of the last 30 days vs the 30 before (total-variation distance).
Flags: stale data (> 30 days), coverage change > 20 %, verdict shift TVD > 0.2. Reports are kept in eval/results/drift/.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from .common import RESULTS, read_json, write_json

DRIFT_DIR = RESULTS / "drift"
STALE_DAYS = 30
COVERAGE_CHANGE = 0.20
TVD_LIMIT = 0.20


def tvd(a: dict[str, int], b: dict[str, int]) -> float | None:
    """Total-variation distance between two count distributions (0 = identical, 1 = disjoint)."""
    na, nb = sum(a.values()), sum(b.values())
    if not na or not nb:
        return None
    keys = set(a) | set(b)
    return round(0.5 * sum(abs(a.get(k, 0) / na - b.get(k, 0) / nb) for k in keys), 3)


def flags(cur: dict[str, Any], prev: dict[str, Any] | None, today: date) -> list[str]:
    out = []
    newest = cur["freshness"]["newest_fetch"]
    if newest and (today - date.fromisoformat(newest)).days > STALE_DAYS:
        out.append(f"stale data: newest evidence fetched {newest} (> {STALE_DAYS} days ago) — run the scouts")
    if prev:
        for plat, n in cur["coverage"]["cards_by_platform"].items():
            before = prev["coverage"]["cards_by_platform"].get(plat)
            if before and abs(n - before) / before > COVERAGE_CHANGE:
                out.append(f"coverage change on {plat}: {before} → {n} cards")
        for plat in set(prev["coverage"]["cards_by_platform"]) - set(cur["coverage"]["cards_by_platform"]):
            out.append(f"platform disappeared: {plat}")
    shift = cur["verdicts"]["tvd_vs_previous_30d"]
    if shift is not None and shift > TVD_LIMIT:
        out.append(f"verdict distribution shifted (TVD {shift}) — re-check rubrics, data or thresholds")
    return out


async def collect(kb_dsn: str, app_dsn: str | None) -> dict[str, Any]:
    import asyncpg

    kb = await asyncpg.connect(kb_dsn)
    try:
        plat = {
            r["platform"]: r["n"]
            for r in await kb.fetch(
                "SELECT platform, count(DISTINCT card_id) AS n FROM card_sources GROUP BY platform ORDER BY platform"
            )
        }
        fresh = await kb.fetchrow(
            "SELECT max(fetched_at)::date AS newest, count(*) AS total, "
            "count(*) FILTER (WHERE fetched_at > now() - interval '30 days') AS recent FROM card_sources"
        )
        cards = await kb.fetchval("SELECT count(*) FROM cards")
        has_niches = await kb.fetchval("SELECT to_regclass('public.niches') IS NOT NULL")
        niches = (
            {r["status"]: r["n"] for r in await kb.fetch("SELECT status, count(*) AS n FROM niches GROUP BY status")}
            if has_niches
            else {}
        )
        last_ingest = await kb.fetchval("SELECT max(coalesce(finished_at, started_at)) FROM ingestion_runs")
    finally:
        await kb.close()
    recent: dict[str, int] = {}
    before: dict[str, int] = {}
    if app_dsn:
        app = await asyncpg.connect(app_dsn)
        try:
            for r in await app.fetch(
                "SELECT verdict, count(*) FILTER (WHERE created_at > now() - interval '30 days') AS a, "
                "count(*) FILTER (WHERE created_at <= now() - interval '30 days' "
                "AND created_at > now() - interval '60 days') AS b "
                "FROM verdicts GROUP BY verdict"
            ):
                recent[r["verdict"]], before[r["verdict"]] = r["a"], r["b"]
        finally:
            await app.close()
    return {
        "freshness": {
            "newest_fetch": fresh["newest"].isoformat() if fresh["newest"] else None,
            "evidence_records": fresh["total"],
            "fetched_last_30d": fresh["recent"],
            "last_ingestion": last_ingest.isoformat() if last_ingest else None,
        },
        "coverage": {"cards": cards, "cards_by_platform": plat, "niches_by_status": niches},
        "verdicts": {
            "last_30d": {k: v for k, v in recent.items() if v},
            "previous_30d": {k: v for k, v in before.items() if v},
            "tvd_vs_previous_30d": tvd(recent, before),
        },
    }


async def drift(kb_dsn: str | None = None, app_dsn: str | None = None, out_dir: Path = DRIFT_DIR) -> dict[str, Any]:
    kb_dsn = kb_dsn or os.environ["KB_DATABASE_URL"]
    app_dsn = app_dsn if app_dsn is not None else os.environ.get("APP_DATABASE_URL", "").replace("+asyncpg", "") or None
    cur = await collect(kb_dsn, app_dsn)
    previous = sorted(out_dir.glob("drift_*.json")) if out_dir.exists() else []
    prev = read_json(previous[-1]) if previous else None
    today = datetime.now(UTC).date()
    cur["generated_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    cur["compared_with"] = previous[-1].name if previous else None
    cur["flags"] = flags(cur, prev, today)
    write_json(out_dir / f"drift_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}.json", cur)
    print(json.dumps(cur, indent=2, default=str))  # in the cluster the job log is where the report is read
    print(f"drift report: {len(cur['flags'])} flag(s)")
    for f in cur["flags"]:
        print("  !", f)
    return cur
