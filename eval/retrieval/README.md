# Retrieval evaluation

- `queries.yaml` — 24 hand-written queries. Relevance is a hand-written rule per query (an unambiguous phrase, or at least two topic words), so the same set judges any snapshot of the corpus.
- `run_eval.py` — loads the snapshot, runs every query in four modes (keyword, vector, hybrid, hybrid + rerank) and writes `eval/results/retrieval.json` (Recall@5, MRR@10, nDCG@10, P@5, per-query top 3).
- `test_retrieval_gate.py` — CI gate: fails if hybrid + rerank drops more than 0.02 below `baseline.json`, or falls below a single method.

## Results (27 Nov 2026, 2,423 real cards from GitHub, CI models: hashing embedder + lexical reranker)

| Mode | Recall@5 | MRR@10 | nDCG@10 | P@5 |
|---|---|---|---|---|
| keyword | 0.783 | 0.831 | 0.774 | 0.783 |
| vector | 0.800 | 0.861 | 0.771 | 0.800 |
| hybrid | 0.817 | 0.896 | 0.797 | 0.817 |
| hybrid + rerank | 0.833 | 0.902 | 0.836 | 0.833 |

After targeted issues were added (4,305 records → 2,423 cards): hybrid + rerank nDCG@10 **0.859** (keyword 0.781, vector 0.788).

After adding 3,000 Hacker News stories (7,305 records → **5,275 cards**, GitHub + HN, 23 merged across platforms):

| Mode | Recall@5 | MRR@10 | nDCG@10 | P@5 |
|---|---|---|---|---|
| keyword | 0.817 | 0.903 | 0.811 | 0.817 |
| vector | 0.800 | 0.931 | 0.781 | 0.800 |
| hybrid | 0.850 | 0.958 | 0.827 | 0.850 |
| hybrid + rerank | 0.850 | 0.897 | 0.825 | 0.850 |

The CI lexical reranker now helps some queries and hurts others (DDR-005); `baseline.json` holds these numbers.

Production models (`EMBEDDER=bge RERANKER=cross`): _run on my machine and add here._

## Manual spot-check (to fill in)
| Query | Top-3 looked right? | Note |
|---|---|---|
| q02 flashcards | | |
| q05 budget | | |
| q12 time tracking | | |
| q15 standup notes | | |
| q21 "app is slow" | | weak — check after HN data |
