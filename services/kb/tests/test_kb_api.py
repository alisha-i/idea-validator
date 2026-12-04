"""Component tests for the KB service (needs PostgreSQL + pgvector: TEST_KB_DSN)."""

import os

import fakeredis.aioredis
import httpx
import pytest
import pytest_asyncio
from kbcore import create_pool
from kbcore.testing import ALL

DSN = os.environ.get("TEST_KB_DSN", "")
pytestmark = [pytest.mark.skipif(not DSN, reason="TEST_KB_DSN not set"), pytest.mark.asyncio]
H = {"X-Internal-Token": "change-me-internal"}


@pytest_asyncio.fixture
async def client():
    from src.main import app

    pool = await create_pool(DSN)
    async with pool.acquire() as c:
        await c.execute(
            "DROP TABLE IF EXISTS gaps, niche_stats, niches, ingestion_runs, chunks, card_sources, cards, "
            "raw_items, kb_meta CASCADE"
        )
    app.state.pool, app.state.redis = pool, fakeredis.aioredis.FakeRedis(decode_responses=True)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://kb") as c:
            yield c
    await pool.close()
    del app.state.pool, app.state.redis


async def test_raw_ingest_now_then_search_with_cache(client):
    r = await client.post("/raw", json={"records": ALL, "ingest_now": True}, headers=H)
    assert r.status_code == 200 and r.json()["ingest"]["added"] == 5
    q = {"query": "weekly study plan from a course outline", "k": 5}
    first = (await client.post("/search", json=q)).json()
    assert first["results"][0]["name"] == "syllabix" and first["cache_hit"] is False
    second = (await client.post("/search", json=q)).json()
    assert second["cache_hit"] is True


async def test_new_data_invalidates_search_cache(client):
    await client.post("/raw", json={"records": ALL[:3], "ingest_now": True}, headers=H)
    q = {"query": "standup notes from git commits"}
    await client.post("/search", json=q)
    await client.post("/raw", json={"records": ALL[3:], "ingest_now": True}, headers=H)
    after = (await client.post("/search", json=q)).json()
    assert after["cache_hit"] is False
    assert after["results"][0]["name"] == "standup-bot"


async def test_raw_requires_internal_token_and_valid_source(client):
    assert (await client.post("/raw", json={"records": ALL})).status_code == 403
    bad = {"records": [{"source": "twitter", "kind": "post", "external_id": "1", "payload": {}}]}
    assert (await client.post("/raw", json=bad, headers=H)).status_code == 422


async def test_pending_card_and_stats(client):
    await client.post("/raw", json={"records": ALL}, headers=H)
    p = (await client.post("/ingest/pending", headers=H)).json()
    assert p["added"] == 5
    st = (await client.get("/stats")).json()
    assert st["cards"] == 5 and st["pending_raw"] == 0
    res = (await client.post("/search", json={"query": "budget app roommates", "k": 1})).json()
    card = (await client.get(f"/cards/{res['results'][0]['card_id']}")).json()
    assert card["sources"][0]["platform"] == "reddit" and card["chunks"]
    assert (await client.get("/cards/card_nothere")).status_code == 404


async def test_filters_and_validation(client):
    await client.post("/raw", json={"records": ALL, "ingest_now": True}, headers=H)
    r = (await client.post("/search", json={"query": "students", "filters": {"sources": ["producthunt"]}})).json()
    assert {x["source"] for x in r["results"]} == {"producthunt"}
    assert (await client.post("/search", json={"query": "x"})).status_code == 422


async def test_health_ready_metrics(client):
    assert (await client.get("/ready")).json() == {"status": "ready"}
    assert "kb_search_total" in (await client.get("/metrics")).text
