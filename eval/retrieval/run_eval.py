#!/usr/bin/env python3
"""Retrieval evaluation (M6): Recall@5, MRR@10 and nDCG@10 for keyword, vector, hybrid and hybrid+rerank.

    TEST_KB_DSN=postgresql://... python eval/retrieval/run_eval.py --snapshot data/snapshot/raw.jsonl.gz

Loads the snapshot into the given (empty or existing) KB database, runs every query in every mode,
judges relevance with the hand-written rules in queries.yaml, and writes eval/results/retrieval.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
from pathlib import Path
from typing import Any

import yaml
from kbcore import create_pool, hybrid_search, migrate
from kbcore.snapshot import import_snapshot

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MODES = ["keyword", "vector", "hybrid", "hybrid_rerank"]


def load_queries() -> list[dict[str, Any]]:
    return yaml.safe_load((HERE / "queries.yaml").read_text(encoding="utf-8"))["queries"]


def relevant(q: dict[str, Any], text: str) -> bool:
    t = " " + re.sub(r"[^a-z0-9+#\- ]", " ", text.lower()) + " "
    if any(f" {e.lower()} " in t for e in q.get("exclude", [])):
        return False
    if any(f" {s.lower()} " in t for s in q.get("strong", [])):
        return True
    hits = sum(1 for w in q.get("terms", []) if f" {w.lower()} " in t)
    return hits >= q.get("min_hits", 2)


async def card_texts(pool) -> dict[str, str]:
    async with pool.acquire() as c:
        rows = await c.fetch("SELECT id, name || ' ' || summary || ' ' || text AS t FROM cards")
    return {r["id"]: r["t"] for r in rows}


def metrics(ranked: list[str], rel: set[str], k_recall: int = 5, k: int = 10) -> dict[str, float]:
    if not rel:
        return {"recall@5": 0.0, "mrr@10": 0.0, "ndcg@10": 0.0, "p@5": 0.0}
    top = ranked[:k]
    recall = len(set(ranked[:k_recall]) & rel) / min(len(rel), k_recall)
    mrr = next((1 / (i + 1) for i, c in enumerate(top) if c in rel), 0.0)
    dcg = sum(1 / math.log2(i + 2) for i, c in enumerate(top) if c in rel)
    idcg = sum(1 / math.log2(i + 2) for i in range(min(len(rel), k)))
    p5 = len(set(ranked[:5]) & rel) / 5
    return {"recall@5": recall, "mrr@10": mrr, "ndcg@10": dcg / idcg if idcg else 0.0, "p@5": p5}


async def evaluate(dsn: str, snapshot: Path | None, load: bool = True) -> dict[str, Any]:
    pool = await create_pool(dsn)
    try:
        await migrate(pool)
        if load and snapshot and snapshot.exists():
            async with pool.acquire() as c:
                empty = (await c.fetchval("SELECT count(*) FROM cards")) == 0
            if empty:
                await import_snapshot(pool, snapshot)
        texts = await card_texts(pool)
        queries = load_queries()
        per_mode: dict[str, list[dict[str, float]]] = {m: [] for m in MODES}
        detail = []
        for q in queries:
            rel = {cid for cid, t in texts.items() if relevant(q, t)}
            row = {"id": q["id"], "query": q["query"], "n_relevant": len(rel)}
            for m in MODES:
                res = await hybrid_search(pool, q["query"], k=10, mode=m, per_card=1)
                ranked = [r["card_id"] for r in res["results"]]
                mt = metrics(ranked, rel)
                per_mode[m].append(mt)
                row[m] = {k: round(v, 3) for k, v in mt.items()}
                if m == "hybrid_rerank":
                    row["embedder"], row["reranker"] = res["embedder"], res["reranker"]
                    row["top3"] = [r["name"] for r in res["results"][:3]]
            detail.append(row)
        judged = [i for i, d in enumerate(detail) if d["n_relevant"] > 0]
        summary = {
            m: {
                k: round(sum(per_mode[m][i][k] for i in judged) / max(len(judged), 1), 3)
                for k in ("recall@5", "mrr@10", "ndcg@10", "p@5")
            }
            for m in MODES
        }
        return {
            "cards": len(texts),
            "queries": len(queries),
            "judged_queries": len(judged),
            "embedder": detail[0].get("embedder") if detail else None,
            "reranker": detail[0].get("reranker") if detail else None,
            "summary": summary,
            "per_query": detail,
        }
    finally:
        await pool.close()


def table(out: dict[str, Any]) -> str:
    lines = [
        f"cards={out['cards']}  queries={out['queries']} (judged {out['judged_queries']})  "
        f"embedder={out['embedder']}  reranker={out['reranker']}",
        f"{'mode':<15}{'Recall@5':>10}{'MRR@10':>10}{'nDCG@10':>10}{'P@5':>8}",
    ]
    for m, s in out["summary"].items():
        lines.append(f"{m:<15}{s['recall@5']:>10.3f}{s['mrr@10']:>10.3f}{s['ndcg@10']:>10.3f}{s['p@5']:>8.3f}")
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", type=Path, default=ROOT / "data" / "snapshot" / "raw.jsonl.gz")
    ap.add_argument("--out", type=Path, default=ROOT / "eval" / "results" / "retrieval.json")
    a = ap.parse_args()
    result = asyncio.run(evaluate(os.environ["TEST_KB_DSN"], a.snapshot))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(table(result))
