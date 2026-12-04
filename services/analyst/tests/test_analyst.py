"""M7 tests. Pure functions always run; DB tests need TEST_KB_DSN (PostgreSQL + pgvector)."""

import os
from datetime import date

import httpx
import numpy as np
import pytest
import pytest_asyncio
from kbcore import create_pool, ingest_records

from src.analysis import classify, distinctive_terms, group_complaints, kmeans, last_months, trend

DSN = os.environ.get("TEST_KB_DSN", "")
needs_db = pytest.mark.skipif(not DSN, reason="TEST_KB_DSN not set")


# ---- pure functions --------------------------------------------------------------
def test_kmeans_separates_obvious_groups_and_is_deterministic():
    rng = np.random.default_rng(0)
    a = rng.normal([5, 0, 0], 0.1, (20, 3))
    b = rng.normal([0, 5, 0], 0.1, (20, 3))
    x = np.vstack([a, b])
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    l1, _ = kmeans(x, 2)
    l2, _ = kmeans(x, 2)
    assert (l1 == l2).all()
    assert len(set(l1[:20])) == 1 and len(set(l1[20:])) == 1 and l1[0] != l1[20]


def test_distinctive_terms_prefer_cluster_specific_words():
    t = distinctive_terms(
        {
            0: ["pomodoro\ntimer focus", "pomodoro-timer\napp", "focus\ntimer"],
            1: ["budget\nexpense tracker", "expense-budget\nmoney", "budget\nplanner"],
        }
    )
    assert "pomodoro" in t[0][:2] and "budget" in t[1][:2]


def test_trend_growth_and_status():
    ref = date(2026, 11, 1)
    months = {k: (1, 0) for k in last_months(ref, 12)[:6]} | {k: (3, 2) for k in last_months(ref, 12)[6:]}
    growth, slope = trend(months, ref)
    assert growth > 0.25 and slope > 0
    assert classify(size=10, growth=growth, recent_activity=30, competition=0.1, size_p75=50) == "rising"
    assert classify(size=80, growth=0.0, recent_activity=5, competition=0.5, size_p75=50) == "saturated"
    assert classify(size=10, growth=0.0, recent_activity=2, competition=0.1, size_p75=50) == "flat"


def test_complaints_grouped_into_gaps_with_evidence():
    chunks = [
        {"chunk_id": "card_a#c1", "text": "Exporting notes to PDF is broken and slow.", "name": "A", "weight": 9},
        {"chunk_id": "card_b#c1", "text": "Export to PDF is missing, please add PDF export.", "name": "B", "weight": 3},
        {"chunk_id": "card_c#c1", "text": "Sync between devices is broken on Android.", "name": "C", "weight": 1},
    ]
    chunks.append({"chunk_id": "card_a#c2", "text": "Also the PDF export is slow again.", "name": "A", "weight": 9})
    gaps = group_complaints(chunks)  # card_a's second chunk must not count as a second complaint
    assert gaps[0]["mentions"] == 2 and set(gaps[0]["evidence_ids"]) == {"card_a#c1", "card_b#c1"}
    assert gaps[0]["products"] == ["A", "B"] and gaps[0]["strength"] > gaps[1]["strength"]


# ---- end to end on a synthetic corpus ---------------------------------------------
def synthetic() -> list[dict]:
    recs = []
    topics = {
        "pomodoro": ("pomodoro focus timer for deep work sessions", ["productivity"]),
        "budget": ("budget expense tracker for personal money", ["finance"]),
        "flashcards": ("spaced repetition flashcards for exam study", ["education"]),
    }
    i = 0
    for t, (desc, topics_) in topics.items():
        for j in range(12):
            i += 1
            # pomodoro gets much busier recently → rising
            month = (j % 6) + (7 if t == "pomodoro" and j >= 3 else 1)
            recs.append(
                {
                    "source": "github",
                    "kind": "repo",
                    "external_id": str(i),
                    "payload": {
                        "id": i,
                        "name": f"{t}-{j}",
                        "html_url": f"https://github.com/u{i}/{t}-{j}",
                        "description": f"{desc} variant {j}",
                        "topics": topics_,
                        "stargazers_count": 10 * j,
                        "created_at": f"2026-{month:02d}-10T00:00:00Z",
                    },
                }
            )
        i += 1
        recs.append(
            {
                "source": "github",
                "kind": "issue",
                "external_id": f"iss{i}",
                "payload": {
                    "id": 90000 + i,
                    "title": f"{t}: export to csv is missing, please add export",
                    "body": "It is annoying that there is no export.",
                    "html_url": f"https://github.com/u{i-12}/{t}-0/issues/1",
                    "repository_url": f"https://api.github.com/repos/u{i-12}/{t}-0",
                    "comments": 5,
                    "reactions": {"total_count": 7},
                    "created_at": "2026-10-01T00:00:00Z",
                },
            }
        )
    return recs


@pytest_asyncio.fixture
async def client():
    from src.main import app

    pool = await create_pool(DSN)
    async with pool.acquire() as c:
        await c.execute(
            "DROP TABLE IF EXISTS gaps, niche_stats, niches, ingestion_runs, chunks, card_sources, cards, "
            "raw_items, kb_meta CASCADE"
        )
    from kbcore import migrate

    await migrate(pool)
    await ingest_records(pool, synthetic())
    from common import LLMClient

    app.state.pool, app.state.llm = pool, LLMClient(base_url="", model="", record_mode="off")
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://m7") as c:
            yield c
    await pool.close()
    del app.state.pool, app.state.llm


@needs_db
@pytest.mark.asyncio
async def test_analyze_builds_named_niches_series_status_and_gaps(client):
    out = (await client.post("/analyze?k=3", headers={"X-Internal-Token": "change-me-internal"})).json()
    assert out["niches"] == 3 and out["cards"] == 36
    niches = (await client.get("/niches")).json()
    names = " ".join(n["name"].lower() for n in niches)
    assert "pomodoro" in names and "budget" in names and ("flashcards" in names or "repetition" in names)
    pomo = next(n for n in niches if "pomodoro" in n["name"].lower())
    assert pomo["status"] == "rising"
    detail = (await client.get(f"/niches/{pomo['id']}")).json()
    assert detail["series"] and detail["gaps"]
    assert all(e.startswith("card_") and "#c" in e for e in detail["gaps"][0]["evidence_ids"])
    assert detail["examples"]


@needs_db
@pytest.mark.asyncio
async def test_match_interests_and_gap_endpoint(client):
    await client.post("/analyze?k=3", headers={"X-Internal-Token": "change-me-internal"})
    best = (await client.post("/match", json={"text": "budget money expense tracking"})).json()[0]
    assert "budget" in best["name"].lower()
    # a one-word wish has no embedding signal; the taxonomy tag share must pick the matching niche
    wish = (await client.post("/match", json={"text": "fintech", "k": 1})).json()[0]
    assert wish["tags"] == ["fintech"] and wish["tag_share"] > 0 and "budget" in wish["name"].lower()
    by_interest = (await client.get("/niches?interests=pomodoro")).json()
    assert "pomodoro" in by_interest[0]["name"].lower()
    gaps = (await client.get("/gaps")).json()
    assert gaps and "export" in gaps[0]["title"].lower()


@needs_db
@pytest.mark.asyncio
async def test_analyze_requires_internal_token(client):
    assert (await client.post("/analyze")).status_code == 403


def test_only_products_are_clustered_discussions_are_evidence():
    """Real HN data (Day 3): discussion threads were treated as products and their titles shown as 'products'."""
    from src.analysis import CHORE, CardRow, clean_sentence, is_product

    def card(signals):
        return CardRow("card_x", "x", "", None, signals, np.zeros(4))

    assert is_product([{"kind": "repo", "text": "markdown editor"}], card({}))
    assert is_product([{"kind": "story", "text": "Neui"}], card({"show_hn": True}))
    assert not is_product([{"kind": "story", "text": "Rust, Zig, or C?"}], card({"show_hn": False}))
    assert not is_product([{"kind": "issue", "text": "export is broken"}], card({}))
    assert is_product([{"kind": "post", "text": "I built a budgeting app for students"}], card({}))
    assert CHORE.search("Link broken in readme.md") and not CHORE.search("Exporting to PDF is broken")
    assert clean_sentence("Hello, It would be great if Colab Pro was offered to students").startswith("It would")
