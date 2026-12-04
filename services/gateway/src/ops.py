"""Ops summary for the UI's Ops screen (M1 → AgenticOps view, Guide §7.3).

Pure functions over the user's runs and approvals — no I/O here, so the numbers are unit-tested.
System-wide dashboards (all users, per-agent latency from traces) live in Prometheus/Grafana (M13).
"""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol


class RunLike(Protocol):
    run_id: str
    kind: str
    status: str
    cost: float
    latency: float
    budget: float
    result: dict[str, Any] | None
    created_at: datetime


class ApprovalLike(Protocol):
    decision: str
    cost_usd: float


def _backend(model: str | None) -> str:
    """Which M10 backend produced a score: the fine-tuned model, the hosted fallback or the rubric baseline."""
    m = (model or "").lower()
    if m.startswith("model:"):
        return "fine-tuned"
    if m.startswith("hosted:"):
        return "hosted"
    if "baseline" in m or "heuristic" in m:
        return "rubric baseline"
    return "none" if m in ("", "none") else "other"


def _verdicts(result: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not result:
        return []
    if result.get("verdict"):
        return [result["verdict"]]
    return [i["verdict"] for i in result.get("ideas", []) if i.get("verdict")]


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return round(values[0], 1)
    return round(statistics.quantiles(values, n=100, method="inclusive")[int(q) - 1], 1)


def summarize(runs: list[RunLike], approvals: list[ApprovalLike], now: datetime | None = None, days: int = 14) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    done = [r for r in runs if r.status == "succeeded"]
    verdicts = [v for r in done for v in _verdicts(r.result)]
    priced = [r for r in done if r.kind in ("validate", "whatif", "challenge") and not (r.result or {}).get("cache_hit")]
    cache_hits = sum(1 for r in done if (r.result or {}).get("cache_hit"))
    backends = Counter(_backend(s.get("model")) for v in verdicts for s in v.get("scores", []))
    injections = sum(
        1 for r in done for n in (r.result or {}).get("notes", []) if isinstance(n, str) and "injection" in n.lower()
    )
    lat_by_kind = {
        k: {"p50": _pct([r.latency for r in done if r.kind == k], 50), "p95": _pct([r.latency for r in done if r.kind == k], 95)}
        for k in sorted({r.kind for r in done})
    }
    budgets = [r.budget for r in runs if r.budget]
    start = (now - timedelta(days=days - 1)).date()
    series = {(start + timedelta(days=i)).isoformat(): {"runs": 0, "cost_usd": 0.0} for i in range(days)}
    for r in runs:
        created = r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=UTC)
        key = created.date().isoformat()
        if key in series:
            series[key]["runs"] += 1
            series[key]["cost_usd"] = round(series[key]["cost_usd"] + (r.cost or 0.0), 6)
    return {
        "runs": {
            "total": len(runs),
            "by_status": dict(Counter(r.status for r in runs)),
            "by_kind": dict(Counter(r.kind for r in runs)),
        },
        "verdicts": dict(Counter(v.get("verdict", "UNKNOWN") for v in verdicts)),
        "stability": dict(Counter(v.get("stability", "STABLE") for v in verdicts)),
        "cost": {
            "total_usd": round(sum(r.cost or 0.0 for r in runs), 6),
            "per_verdict_usd": round(statistics.mean([r.cost or 0.0 for r in priced]), 6) if priced else 0.0,
            "budget_per_run_usd": round(statistics.mean(budgets), 4) if budgets else 0.0,
        },
        "cache": {"hits": cache_hits, "rate": round(cache_hits / len(done), 3) if done else 0.0},
        "latency_ms": lat_by_kind,
        "scorer_backends": dict(backends),
        "fallback_rate": round(1 - backends.get("fine-tuned", 0) / sum(backends.values()), 3) if backends else None,
        "approvals": dict(Counter(a.decision for a in approvals)),
        "blocked_injections": injections,
        "daily": [{"day": d, **v} for d, v in series.items()],
        "generated_at": now.isoformat(timespec="seconds"),
    }
