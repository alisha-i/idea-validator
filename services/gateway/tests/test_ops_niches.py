"""Ops summary (cost per verdict, cache, backends, approvals) and the M7 niche proxy."""

from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
import pytest

from src.clients import set_analyst_transport
from src.core.config import get_settings
from src.ops import summarize

from .conftest import IDEA, PROFILE, fake_verdict, internal_headers, signup

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)


@dataclass
class R:
    run_id: str
    kind: str = "validate"
    status: str = "succeeded"
    cost: float = 0.0
    latency: float = 1000.0
    budget: float = 0.05
    result: dict | None = field(default_factory=dict)
    created_at: datetime = NOW


@dataclass
class A:
    decision: str
    cost_usd: float = 0.02


def _v(verdict: str, model: str) -> dict:
    v = fake_verdict("i", verdict)
    for s in v["scores"]:
        s["model"] = model
    return v


def test_summarize_counts_cost_cache_backends_and_injections() -> None:
    runs = [
        R("r1", cost=0.004, latency=900, result={"verdict": _v("GO", "model:scorer-lora@v1")}),
        R("r2", cost=0.006, latency=1500,
          result={"verdict": _v("PIVOT", "hosted:x"), "notes": ["injection removed from card_x"]}),
        R("r3", cost=0.0, latency=0, result={"verdict": _v("PIVOT", "model:scorer-lora@v1"), "cache_hit": True}),
        R("r4", kind="discover", cost=0.01, result={"ideas": [{"verdict": _v("NO-GO", "rubric-baseline@v1")}]}),
        R("r5", status="failed", result=None),
    ]
    out = summarize(runs, [A("approved"), A("declined"), A("approved")], now=NOW)
    assert out["runs"]["total"] == 5 and out["runs"]["by_status"] == {"succeeded": 4, "failed": 1}
    assert out["verdicts"] == {"GO": 1, "PIVOT": 2, "NO-GO": 1}
    assert out["cost"]["per_verdict_usd"] == 0.005  # cache hit and discover are not "a paid verdict"
    assert out["cache"] == {"hits": 1, "rate": 0.25}
    assert out["scorer_backends"] == {"fine-tuned": 12, "hosted": 6, "rubric baseline": 6}
    assert out["fallback_rate"] == 0.5
    assert out["approvals"] == {"approved": 2, "declined": 1}
    assert out["blocked_injections"] == 1
    assert len(out["daily"]) == 14 and out["daily"][-1] == {"day": "2026-11-28", "runs": 5, "cost_usd": 0.02}


def test_summarize_empty_is_safe() -> None:
    out = summarize([], [], now=NOW)
    assert out["runs"]["total"] == 0 and out["cache"]["rate"] == 0.0 and out["fallback_rate"] is None


@pytest.mark.asyncio
async def test_ops_summary_endpoint_uses_only_my_runs(client) -> None:
    h = await signup(client)
    await client.put("/profile", json=PROFILE, headers=h)
    run = (await client.post("/validate", json={"idea": IDEA}, headers=h)).json()
    await client.post(f"/internal/runs/{run['run_id']}/result", headers=internal_headers(),
                      json={"status": "succeeded", "result": {"verdict": fake_verdict(run["idea_id"])}, "cost_usd": 0.004})
    other = await signup(client, "omar@example.com")
    mine = (await client.get("/ops/summary", headers=h)).json()
    theirs = (await client.get("/ops/summary", headers=other)).json()
    assert mine["runs"]["total"] == 1 and mine["verdicts"] == {"PIVOT": 1} and mine["cost"]["per_verdict_usd"] == 0.004
    assert theirs["runs"]["total"] == 0
    assert (await client.get("/ops/summary")).status_code == 401


@pytest.mark.asyncio
async def test_niches_proxy_passes_interests_and_reports_offline(client, monkeypatch) -> None:
    h = await signup(client)
    await client.put("/profile", json=PROFILE, headers=h)
    off = (await client.get("/niches", headers=h)).json()
    assert off == {"available": False, "niches": []}  # ANALYST_URL not set → offline state, not an error

    seen: list[httpx.URL] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req.url)
        if req.url.path == "/niches":
            return httpx.Response(200, json=[{"id": "n1", "name": "Study planning", "status": "rising", "size": 40}])
        return httpx.Response(200, json={"id": "n1", "series": [], "gaps": []})

    monkeypatch.setenv("ANALYST_URL", "http://analyst:8000")
    get_settings.cache_clear()
    set_analyst_transport(httpx.MockTransport(handler))
    try:
        on = (await client.get("/niches", headers=h)).json()
        assert on["available"] and on["niches"][0]["status"] == "rising"
        assert seen[0].params["interests"] == "education"
        assert (await client.get("/niches/n1", headers=h)).json()["id"] == "n1"
    finally:
        set_analyst_transport(None)
