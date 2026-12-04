# DDR-005 — Hybrid search with reranking for the knowledge base

**Status:** Accepted (27 Nov 2026)

**Context.** Every score must cite evidence from M6, so retrieval quality directly limits verdict quality. Product names ("pomatez", "InvoicePlane") need exact matching; descriptions of problems need semantic matching.

**Options.** (1) Vector only (pgvector cosine). (2) Keyword only (Postgres full-text). (3) Both, fused with Reciprocal Rank Fusion (RRF, k = 60). (4) Option 3 + a reranker over the fused top 60.

**Measurement.** 24 hand-written queries (`eval/retrieval/queries.yaml`) over the real snapshot (2,423 cards collected from GitHub through M5 on 27 Nov), relevance judged by hand-written rules, CI configuration (deterministic hashing embedder, BM25-style lexical reranker):

| Mode | Recall@5 | MRR@10 | nDCG@10 | P@5 |
|---|---|---|---|---|
| keyword only | 0.783 | 0.831 | 0.774 | 0.783 |
| vector only | 0.800 | 0.861 | 0.771 | 0.800 |
| hybrid (RRF) | 0.817 | 0.896 | 0.797 | 0.817 |
| **hybrid + rerank** | **0.833** | **0.902** | **0.836** | **0.833** |

After adding 1,639 targeted issues (complaints about the top products of each niche, Day 3) the same 24 queries give:

| Mode | Recall@5 | MRR@10 | nDCG@10 | P@5 |
|---|---|---|---|---|
| keyword only | 0.783 | 0.897 | 0.781 | 0.783 |
| vector only | 0.825 | 0.904 | 0.788 | 0.825 |
| hybrid (RRF) | 0.817 | 0.922 | 0.813 | 0.817 |
| **hybrid + rerank** | **0.858** | **0.923** | **0.859** | **0.858** |

After adding **3,000 Hacker News stories** (Day 3b — 7,305 records → 5,275 cards on two platforms, 23 cards merged
across platforms). The corpus doubled and gained discussion threads, so the numbers are not comparable one-to-one:

| Mode | Recall@5 | MRR@10 | nDCG@10 | P@5 |
|---|---|---|---|---|
| keyword only | 0.817 | 0.903 | 0.811 | 0.817 |
| vector only | 0.800 | 0.931 | 0.781 | 0.800 |
| hybrid (RRF) | **0.850** | **0.958** | **0.827** | **0.850** |
| hybrid + rerank | **0.850** | 0.897 | 0.825 | **0.850** |

**What this changed.** With natural-language HN threads in the corpus the CI lexical reranker no longer beats plain
hybrid: it wins q15, q17, q18, q22 (e.g. q18 quiz generator 0.44 → 1.00) and loses q01, q06, q14, q20 (q01 study
planner 0.62 → 0.09 — "Ask HN" threads with many query words outrank actual study tools). Fusion is still the best
single choice (recall 0.850 vs 0.817 / 0.800). I kept the reranker stage because production uses the cross-encoder,
which reads the query and passage together instead of counting words, and recorded this as a measured weakness of the
CI reranker rather than tuning it on 24 queries (that would overfit the gate). The baseline was reset to the new
numbers in the same PR, with the old ones kept in `baseline.json`'s note.

**Measured on my laptop (27 Nov, Docker Desktop, ~4 CPU cores for containers).** Importing the 7,305-record
snapshot with the production embedder (`bge-small`, CPU) embedded the 4,305 GitHub records but had not finished the
3,000 Hacker News records after more than 40 minutes at ~370 % CPU. For the local demo the stack runs with
`EMBEDDER=hash RERANKER=lexical` in `.env` (the same models CI gates on, so the quality numbers above are exactly what
the demo serves: recall@5 0.850). The production models stay the default in the images and the Kubernetes overlay;
production-model numbers are measured once in a long batch run, not on every start. Lesson: embedding cost belongs in
the ingestion Job's resource plan (G §9) — a laptop CPU is roughly 10–20× slower than the hash embedder here.

**Decision.** Option 4. Production uses `bge-small-en-v1.5` embeddings and the `ms-marco-MiniLM-L-6-v2` cross-encoder (baked into the KB and ingestion images); CI uses the deterministic pair so the gate is reproducible. The gate (`eval/retrieval/test_retrieval_gate.py`) fails a PR if any hybrid+rerank metric drops more than 0.02 below `eval/retrieval/baseline.json`.

**Why.** Hybrid + rerank improves nDCG@10 by +0.062 over keyword-only and +0.065 over vector-only. Keyword search wins on exact names (q06 resume builders), vector search on paraphrases (q11 kanban), and the fusion keeps both.

**An experiment that did not help.** Light suffix stemming in the lexical reranker (to match "exporting" with "export", query q22) *lowered* nDCG@10 from 0.836 to 0.812: it helped q11 and q12 but hurt seven others (e.g. q13 invoices 1.00 → 0.79, q21 0.34 → 0.17). Reverted; q22 stays a known weak query (feature-request issues rarely say "export" in the title).

**Known weak queries.** q01 (study planner — only 17 relevant cards in a GitHub-only corpus), q21 (complaints about slowness), q22 (export requests). After Hacker News: q22 improved (0.32 → 0.64 with rerank), q01 got *worse* under the lexical reranker (see above).

**Cost.** Two retrieval passes + rerank: ~40–120 ms per query on the laptop with the deterministic models; the cross-encoder adds CPU time, so the KB has larger CPU/memory requests than other services. Results are cached in Redis with a key that includes the KB data version, embedder and reranker.

**AI use.** Search code and evaluation harness drafted with an AI assistant; queries and relevance rules reviewed by me; the stemming experiment and its rollback were measured, not guessed.
