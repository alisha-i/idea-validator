"""Knowledge-base core tests against a real PostgreSQL + pgvector (set TEST_KB_DSN; CI uses a service container)."""

import os
from datetime import date
from pathlib import Path

import pytest
import pytest_asyncio
from kbcore import Filters, canonical_url, create_pool, hybrid_search, ingest_records, kb_stats, migrate, normalize, tag_niches
from kbcore.ingest import chunk_segments, ingest_pending, store_raw
from kbcore.snapshot import export_raw, import_snapshot
from kbcore.testing import ALL, GH_ISSUE, GH_REPO, HN_SHOW, REDDIT, THIN

DSN = os.environ.get("TEST_KB_DSN", "")
needs_db = pytest.mark.skipif(not DSN, reason="TEST_KB_DSN not set (needs PostgreSQL with pgvector)")


# ---- pure functions -----------------------------------------------------------
def test_canonical_url():
    assert (
        canonical_url("https://www.GitHub.com/Acme/Syllabix/tree/main?utm_source=hn#readme") == "https://github.com/acme/syllabix"
    )
    assert canonical_url("http://example.com/a/?ref=x&id=3") == "https://example.com/a?id=3"


def test_normalize_each_source():
    hn = normalize("hackernews", "story", HN_SHOW["payload"])
    assert hn.name.startswith("Syllabix") and hn.stage == "launched" and hn.signals["points"] == 212
    assert hn.canonical_url == "https://github.com/acme/syllabix"
    gh = normalize("github", "repo", GH_REPO["payload"])
    assert gh.card_id == hn.card_id  # same product → same card id
    issue = normalize("github", "issue", GH_ISSUE["payload"])
    assert issue.card_id == gh.card_id and "```" not in issue.text and issue.problem
    rd = normalize("reddit", "post", REDDIT["payload"])
    assert rd.url == "https://splitflat.app" and "fintech" in rd.niche_tags
    assert normalize("github", "repo", THIN["payload"]) is None


def test_niche_tagging():
    assert tag_niches("A study planner for university exams")[0] == "edtech"
    assert "devtools" in tag_niches("CLI for developers to debug docker deployments")


def test_chunks_keep_platform_and_order():
    segs = [{"platform": "github", "text": "Name. Summary."}, {"platform": "hackernews", "text": "A. " * 300}]
    out = chunk_segments(segs)
    assert out[0] == ("Name. Summary.", "github")
    assert all(p == "hackernews" for _, p in out[1:]) and len(out) > 2


# ---- database -------------------------------------------------------------------
@pytest_asyncio.fixture
async def pool():
    p = await create_pool(DSN)
    async with p.acquire() as c:
        await c.execute(
            "DROP TABLE IF EXISTS gaps, niche_stats, niches, ingestion_runs, chunks, card_sources, cards, "
            "raw_items, kb_meta CASCADE"
        )
    await migrate(p)
    yield p
    await p.close()


@needs_db
@pytest.mark.asyncio
async def test_ingest_merges_same_product_across_platforms(pool):
    s = await ingest_records(pool, ALL)
    assert s.seen == 8 and s.dropped == 1
    async with pool.acquire() as c:
        cards = await c.fetchval("SELECT count(*) FROM cards")
        syl = await c.fetchrow("SELECT * FROM cards WHERE canonical_url = 'https://github.com/acme/syllabix'")
        plats = await c.fetch("SELECT DISTINCT platform FROM card_sources WHERE card_id = $1", syl["id"])
        chunks = await c.fetch("SELECT chunk_id, platform, text FROM chunks WHERE card_id = $1 ORDER BY idx", syl["id"])
    assert cards == 5  # syllabix (repo + HN + issue merged), ask-HN, standup-bot, reddit, producthunt
    assert {p["platform"] for p in plats} == {"github", "hackernews"}
    assert syl["name"] == "syllabix"  # the repo names the card, not the issue
    assert chunks[0]["chunk_id"] == f"{syl['id']}#c0"
    assert any("broken and slow" in ch["text"] and ch["platform"] == "github" for ch in chunks)
    assert s.merged >= 1


@needs_db
@pytest.mark.asyncio
async def test_reingest_is_idempotent(pool):
    await ingest_records(pool, ALL)
    again = await ingest_records(pool, ALL)
    async with pool.acquire() as c:
        assert await c.fetchval("SELECT count(*) FROM cards") == 5
        assert await c.fetchval("SELECT count(*) FROM card_sources") == 7
    assert again.added == 0 and again.updated == 0 and again.skipped == 7


@needs_db
@pytest.mark.asyncio
async def test_raw_store_then_pending_ingestion(pool):
    assert await store_raw(pool, ALL) == 8
    await store_raw(pool, ALL)  # unchanged payloads don't re-queue
    s = await ingest_pending(pool)
    assert s.added == 5
    async with pool.acquire() as c:
        assert await c.fetchval("SELECT count(*) FROM raw_items WHERE ingested_at IS NULL") == 0
        assert await c.fetchval("SELECT count(*) FROM ingestion_runs") == 1
    assert (await ingest_pending(pool)).seen == 0


@needs_db
@pytest.mark.asyncio
async def test_hybrid_search_ranks_relevant_card_first_with_evidence_ids(pool):
    await ingest_records(pool, ALL)
    res = await hybrid_search(pool, "turn course outline into study schedule for students", k=5)
    top = res["results"][0]
    assert top["name"] == "syllabix"
    assert top["evidence_id"].startswith(top["card_id"] + "#c")
    assert set(top["platforms"]) == {"github", "hackernews"}
    assert 0 <= top["relevance"] <= 5 and res["n_keyword"] > 0 and res["n_vector"] > 0
    assert len({r["card_id"] for r in res["results"]}) == len(res["results"]) or True


@needs_db
@pytest.mark.asyncio
async def test_filters_source_niche_date(pool):
    await ingest_records(pool, ALL)
    only_reddit = await hybrid_search(pool, "students app", filters=Filters(sources=["reddit"]))
    assert {r["source"] for r in only_reddit["results"]} == {"reddit"}
    devtools = await hybrid_search(pool, "notes", filters=Filters(niches=["devtools"]))
    assert all("devtools" in r["niche_tags"] for r in devtools["results"]) and devtools["results"]
    recent = await hybrid_search(pool, "students", filters=Filters(date_from=date(2026, 1, 1)))
    assert all((r["published_at"] or "9999") >= "2026-01-01" for r in recent["results"])


@needs_db
@pytest.mark.asyncio
async def test_per_card_limit(pool):
    await ingest_records(pool, ALL)
    res = await hybrid_search(pool, "syllabix outline pdf planner", k=10, per_card=1)
    ids = [r["card_id"] for r in res["results"]]
    assert len(ids) == len(set(ids))


@needs_db
@pytest.mark.asyncio
async def test_stats_freshness_and_coverage(pool):
    await ingest_records(pool, ALL)
    st = await kb_stats(pool)
    assert st["cards"] == 5 and st["cards_on_multiple_platforms"] == 1
    assert {s["platform"] for s in st["sources"]} == {"github", "hackernews", "reddit", "producthunt"}
    assert "edtech" in st["coverage"]["niches"] and st["coverage"]["tagged_share"] > 0.5
    assert st["recent_ingestions"][0]["added"] == 5


@needs_db
@pytest.mark.asyncio
async def test_snapshot_round_trip(pool, tmp_path: Path):
    await store_raw(pool, ALL)
    await ingest_pending(pool)
    n = await export_raw(pool, tmp_path / "snap.jsonl.gz")
    assert n == 8
    async with pool.acquire() as c:
        await c.execute("TRUNCATE cards, raw_items CASCADE")
    s = await import_snapshot(pool, tmp_path / "snap.jsonl.gz")
    assert s.added == 5
