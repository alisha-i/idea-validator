"""CI retrieval quality gate (Guide §8.1): fails if retrieval quality drops below the stored baseline.

Runs the 24 hand-written queries over the committed snapshot with the deterministic CI embedder,
and compares hybrid+rerank to eval/retrieval/baseline.json (tolerance 0.02 per metric).
"""

import asyncio
import json
import os
from pathlib import Path

import pytest
from kbcore import create_pool

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SNAPSHOT = ROOT / "data" / "snapshot" / "raw.jsonl.gz"
DSN = os.environ.get("TEST_KB_DSN", "")
TOLERANCE = 0.02

pytestmark = pytest.mark.skipif(not DSN or not SNAPSHOT.exists(), reason="needs TEST_KB_DSN and data/snapshot/raw.jsonl.gz")


async def _fresh_eval():
    import sys

    sys.path.insert(0, str(HERE))
    from run_eval import evaluate  # type: ignore

    pool = await create_pool(DSN)
    async with pool.acquire() as c:
        await c.execute(
            "DROP TABLE IF EXISTS gaps, niche_stats, niches, ingestion_runs, chunks, card_sources, cards, "
            "raw_items, kb_meta CASCADE"
        )
    await pool.close()
    return await evaluate(DSN, SNAPSHOT)


@pytest.fixture(scope="module")
def result():
    return asyncio.run(_fresh_eval())


def test_enough_queries_are_judged(result):
    assert result["queries"] >= 20
    assert result["judged_queries"] >= 20, "every query needs at least one relevant card in the snapshot"


def test_hybrid_rerank_not_below_baseline(result):
    baseline = json.loads((HERE / "baseline.json").read_text())
    got = result["summary"]["hybrid_rerank"]
    failures = {k: (got[k], v) for k, v in baseline["hybrid_rerank"].items() if got[k] < v - TOLERANCE}
    assert not failures, f"retrieval quality dropped below baseline: {failures}"


def test_hybrid_beats_single_methods(result):
    s = result["summary"]
    assert s["hybrid_rerank"]["ndcg@10"] >= s["keyword"]["ndcg@10"] - TOLERANCE
    assert s["hybrid_rerank"]["ndcg@10"] >= s["vector"]["ndcg@10"] - TOLERANCE
