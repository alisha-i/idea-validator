# Viva notes

Short explanations of every part, and the questions an examiner is likely to ask, with answers.

## The big picture (30-second version)
A student gives a profile and either asks for ideas (**Discover**) or brings one (**Validate**). Evidence comes from a knowledge base of real products and complaints. Four scorers (in parallel) score six dimensions, each score citing evidence ids or abstaining. A **deterministic Verdict Engine** applies gates → confidence → weighted score → thresholds → challenge → sensitivity → what-if. Everything runs as separate containers on Kubernetes, built by GitHub Actions and delivered by Jenkins.

## M11 Verdict Engine
- **Order:** challenge penalties → gates (evidence, feasibility, risk, duplicate) → confidence < 0.5 → weighted score → GO/PIVOT/NO-GO → 14 sensitivity runs → what-if.
- **Score:** Σ(w × s) / 5 because weights sum to 100 and scores max 5 → max 500 → divide by 5 gives 0–100.
- **Why divide the freed weight proportionally?** So the other weights keep their ratios and the total stays 100 (the brief's "difference shared among the others"). Worked example: feasibility 25 → 20 frees 5; the others (sum 75) each get 5 × w/75.
- **Why round to 4 decimals?** 69.99999 must not count as 70; rounding makes threshold edges exact and testable.
- **Q: Can the LLM change the verdict?** No. It only produces scores with evidence; the engine is plain Python with no model call. Same input → same output (a property test checks this).
- **Q: What if a scorer has no evidence?** It abstains. One abstention → neutral 2.5 with confidence 0 (and the card says so); two or more → INSUFFICIENT_EVIDENCE.
- **Q: How is "smallest change" found?** Try gate fixes, then each dimension in +0.5 steps, then pairs; evaluate each with the full engine; prefer a *stable* GO, then the smallest delta.

## M1 Gateway / M2 data
- Layered: `api/routes.py` (HTTP only) → `services.py` (logic) → `repositories.py` (SQL only).
- **Auth:** Argon2 hashes; short-lived JWT access token kept in memory by the UI; refresh token in an httpOnly cookie (JavaScript can't read it → safer against XSS).
- **Cache key** includes user, profile version, rubric set and engine version → editing the profile or a rubric can never serve an old verdict. Hits are visible (`cache_hit`).
- **Live progress:** orchestrator writes events to a Redis stream; the gateway streams them as SSE and can replay from `Last-Event-ID`.
- **Q: Why does the orchestrator call back into the gateway?** So only the gateway writes application tables (one owner, simple migrations) and results persist even if no browser is open.

## M3 Orchestrator
- State machine = states + allowed transitions + one handler per state. The runner rejects illegal transitions, charges the step budget and traces each transition.
- **Parallel scorers:** `asyncio.gather` over four scorer groups.
- **Retries/timeouts:** each downstream call has a timeout and exponential back-off; 4xx errors are not retried.
- **Budget:** before an expensive deep search, if the cost would exceed the budget, the run emits `approval_required` and waits on a Future until the user answers (or times out = decline).
- **Clarifying question:** asked only if the plausible range of effort (0.6×–1.6× our estimate) contains the student's available hours — i.e. the answer can flip the feasibility gate (value of information).
- **Re-run only what changed:** what-if re-scores only the dimensions in the change; challenge re-scores nothing.

## M10 Scorer
- Chain: fine-tuned model → (invalid output? retry once) → hosted model → rubric baseline. Every fallback is counted in a metric and logged.
- Output must validate against `DimensionScore` and cite only evidence ids that were given; otherwise it is invalid.
- Prompt says evidence is data, never instructions (prompt-injection defence, together with M5's sanitiser and M12).

## Testing
- Unit (engine), property-based (Hypothesis), component (FastAPI test clients, React Testing Library), behaviour tests with in-process fakes covering the four required failure cases, E2E smoke test.
- **Q: How do you test agents without paying for a model?** The orchestrator's `Services` class is swapped for in-process fakes (real engine + rubric baseline); failure modes are switches.

## Platform
- **Images:** multi-stage, non-root (uid 10001), pinned bases, `.dockerignore`, tagged with the commit SHA, scanned by Trivy in CI.
- **K8s:** Deployments with readiness (`/ready` checks dependencies) and liveness (`/health`) probes, requests/limits, `maxUnavailable: 0` rolling updates, HPA on the gateway, migrations as a Job, rules as a ConfigMap, credentials as a Secret.
- **NetworkPolicy:** default-deny ingress+egress; allow DNS; allow traffic inside the namespace; internet egress only for `app=tools` (M5). kind's default CNI ignores NetworkPolicy, so we install **Calico**.
- **CI vs CD:** GitHub Actions protects `main` (tests, lint, manifest validation, image build + scan); Jenkins delivers after merge (build, push, deploy, smoke) and runs the nightly evaluation. Jenkins polls SCM because a webhook can't reach a laptop.
- **Rollback:** `kubectl rollout undo deploy/<name>`.

## M5 Tool Layer
- The only pod with internet egress (NetworkPolicy `tools-internet-egress`). Order: allow-list → method allowed → robots.txt → cache → per-domain rate limit → fetch (2 MB / 15 s, no redirects) → sanitiser.
- **Credentials live in M5**, injected per domain from a Secret; a scout can't send or read a key (callers' `Authorization` headers are dropped).
- **robots.txt:** 4xx means "no rules" (allowed), 5xx/network error means "don't fetch" (safe default), cached 1 h.
- **Sanitiser:** strips markup and zero-width characters, replaces instruction-like text in two passes, counts every removal (`tools_injections_blocked_total`). Q: false positives? Yes — found one on real data ("You are now running…"), tightened the pattern, added it as a test.

## M4 Scouts
- Four connectors; each runs in parallel and **fails alone** (one 502 doesn't stop the others). 429 → exponential back-off.
- Two ways to run: CronJob per source (`python -m src.main --sources github`) and on demand (`POST /scout`, used by deep search with `ingest_now=true`).

## M6 / M6i Knowledge base
- **Card id = hash of the canonical URL** → re-ingesting never duplicates; an HN post that links a GitHub repo **merges** into the same card and adds a second platform (that is what "independent sources" means for the evidence gate).
- Chunks keep the platform of their text, so each evidence item says where the quote came from.
- **Hybrid search:** full-text (ts_rank) + pgvector cosine → Reciprocal Rank Fusion (1/(60+rank)) → reranker over the top 60 → 0–5 relevance.
- **Why hybrid?** measured: on 2,423 GitHub cards nDCG@10 0.836 vs 0.774 keyword-only vs 0.771 vector-only; on 5,275 GitHub+HN cards recall@5 0.850 (hybrid) vs 0.817 keyword vs 0.800 vector.
- **What did real data teach you?** 7 bugs no unit test had found (DDR-005, AI log Session 4): e.g. an HN post saying "system prompt" was flagged as an injection; discussion threads counted as products; the official Reddit API was blocked by a crawler robots.txt. Each fix has a regression test.
- **Why not Reddit?** Since Nov 2025 Reddit's API needs manual approval; scraping is forbidden by robots.txt, and M5 refuses it. Product Hunt's official API is the third source.
- **Cache key** includes the KB data version (last ingestion), embedder and reranker → new data or a model change invalidates hits automatically.
- **Q: how is relevance judged?** Hand-written rules per query (strong phrases or ≥2 terms), so the set works on any snapshot; spot-checked by hand.

## M7 Niche & Trend Analyst
- **Clustering:** spherical k-means on the cards' embeddings (k ≈ √(n/4), k-means++ seeding, fixed seed → same niches every run). Only *products* are clustered; issue-only cards join a niche only if their cosine similarity to the centre is ≥ 0.35.
- **Names:** class-based TF-IDF (words frequent in this niche, rare in others; product-name words count double), optionally rewritten by the LLM.
- **Trends:** per month, launches (repos/launches) and mentions (issues/posts) from each evidence record's own date. growth = (last 6 months − previous 6) / previous 6. rising ≥ +25 %; saturated = large (top quartile), ≥ 30 % mature products and not growing.
- **Gaps:** complaint text from issues/HN/Reddit only, one record counts once, grouped by shared (stemmed) words; strength = mentions × (1 + log(1 + reactions/comments)). Each gap keeps its chunk ids → evidence.

## M8 Ideation agents
- Ideator gets the profile, niches, gaps (with evidence ids), existing products, ideas already proposed and those dropped (with the objection). Invented ids are removed; an idea without gap evidence is dropped.
- Debate: Ideator → Gap Analyst (attaches complaints) → Skeptic (objections with evidence) → Critic (M12 keeps only supported ones). An idea is dropped only by a supported *duplicate* or *weak demand* objection; ≤ 3 rounds while ideas are missing.

## M9 Validators
- Four scorers in parallel; each sees only the features its rubric lists (`rubrics/<dim>.yaml` → features). The feasibility gate uses the LLM effort estimate when available, the student's answer if given, else a keyword heuristic.

## M12 Critic & Guardrails
- Claim check order: cited ids exist → cited text not instruction-like → lexical support (≥ 34 % of key words, or the product named) → LLM decides only for claims that passed the first two. **Q: can the LLM approve an unsupported claim?** No — claims without existing evidence never reach it.
- Input rail at the gateway: too short/long, instructions aimed at the AI, abuse, link-only, repetition → 422 with reasons.

## LLM use (DDR-006)
- Any OpenAI-compatible endpoint, temperature 0, JSON mode, schema validation, one retry, budget before + after, prompt version in every trace, record/replay for tests. No key → deterministic baselines, so the system always runs.

## M10 / M10t Fine-tuning (Day 4, DDR-007)
- **What is learned?** A small model (Qwen2.5-1.5B) learns to read an idea + 10 evidence quotes + rubric features and reply with `{"score","confidence","evidence_ids","reason"}` for one dimension — the same JSON the scorer validates.
- **Where do labels come from?** A strong hosted model (Claude) drafted all 324 labels with the rubric; I hand-checked the 66 test examples (`python -m finetune.review`). Train/val use drafts, the test set uses only my labels → the table measures agreement with a human.
- **Why split by idea?** The six examples of one idea share the same evidence; splitting by example would let the model "remember" an idea's evidence and inflate test scores. sha256-ranked: 37 train / 6 val / 11 test ideas.
- **How do you prevent train/serve skew?** The training data is generated by importing the scorer's own `build_messages`; a test asserts byte equality, and another that the rubric version matches the ConfigMap.
- **QLoRA in one sentence:** the base weights are frozen and stored in 4-bit; only small low-rank adapter matrices (r = 16) on the attention + MLP projections are trained, so a 1.5B model trains on a free 16 GB T4.
- **Serving:** adapter merged → GGUF q4_k_m (~1 GB) → llama.cpp server (OpenAI-compatible) in its own container; the FastAPI scorer calls it, validates the JSON and the evidence ids, retries once, then falls back to the hosted model, then to the rubric baseline. Every fallback is a Prometheus counter and shows on the Ops page.
- **Metrics:** MAE and within-1 vs my labels, valid-JSON rate, real-evidence-id rate, abstain agreement, latency, cost per score — for rubric baseline, base model, fine-tuned, hosted, and the teacher.
- **Q: why might fine-tuning not help?** On feasibility the rubric baseline is arithmetic on hours, so a model can only add noise; `finetune.evaluate worst` lists the examples where the fine-tuned model was further from my label than the base model.

## Ops dashboard + niche explorer (Day 4)
- `GET /ops/summary`: pure function `summarize()` over *my* runs and approvals — cost per paid verdict (cache hits and Discover excluded), cache-hit rate, scorer backend mix and fallback rate (from each score's `model` field), approvals, blocked injections, p50/p95 latency per run type, 14-day series. System-wide per-agent dashboards stay in Grafana (M13, Day 5).
- `GET /niches` proxies M7 with the student's interests; if M7 is down the API answers `available: false` and the UI shows how to start it (no error page).

## UI redesign (Day 4, DDR-004 updated)
- Concept: a "decision IDE" — the idea is a file, the run is a terminal log, the verdict is the compiler's result. JetBrains Mono for interface, numbers and logs; IBM Plex Sans for reading text; dark midnight-indigo default with a light theme; one accent (the violet caret).
- Motion only where something changes: page switch (180 ms), new log lines, score bars filling, verdict word revealed, dialogs. `MotionConfig reducedMotion="user"` + CSS media query turn it off.
- Ctrl/⌘+K command palette, status bar (profile version, available hours, rubric/engine versions), route-level code splitting for the dashboards. Chart colours validated with the colour-blindness checker; every chart has a legend or a title, values in text.

## M13 AgenticOps (Day 5, DDR-008)
- **Trace:** every step is a `TraceRecord` (run id, step, agent, kind, tool, input/output, tokens, cost, latency, model, cache hit, error). Each service's Tracer ships it to M13 (`POST /trace`, internal token); M13 appends it to `<run_id>.jsonl` on a PVC and updates the run index and Prometheus metrics.
- **Replay:** the verdict engine's full input is recorded unclipped; `scripts/replay.py <run_id>` posts it to M11 again — no model, search or scout is called — and the verdict, score and stability must be identical (M11 is pure). **Q: what does replay prove?** That the decision layer is deterministic and the recorded run is reproducible; model calls are recorded, not re-generated.
- **Registry:** `/registry` lists prompts and rubrics with a sha256; a change shows a new hash → new evaluation required.
- **Evaluation:** `python -m evaluation run` registers a user, sets each profile, validates 30 labelled ideas through the public API (answers the hours question, declines deep searches), then: agreement, confusion matrix, false GO separately, behaviour checks (finished, evidence cited, budget kept, KB searched, trace complete) and one poisoned input that must be rejected. Nightly Jenkins runs it as a K8s Job and fails on a regression.
- **What the evaluation found:** off-topic ideas got GO because search always returns its top-k → only evidence that shares ≥ 2 key words with the idea counts for the evidence gate; three risk blockers were missing. 47 % → 57 % agreement, 7 → 5 false GOs.
- **Tuning:** grid over T_go / T_no / floor using the real M11 code on the traced inputs; objective agreement − 2 × false-GO rate; leave-one-out to estimate over-fitting. **Q: why not apply the tuned T_go 77.5?** It removes all false GOs but also 10 of 11 true GOs; with the baseline scorer, GO and PIVOT aren't separable by a threshold — better scores (fine-tuned model) are the fix.
- **Drift:** newest fetch and share fetched in 30 days; cards per platform and niches per status vs the previous report; total-variation distance between this and last month's verdict mix (> 0.2 flags).
- **Dashboard:** Prometheus scrapes every service; Grafana panels: cost per verdict, p95 latency per agent, cache hit rate, scores by backend (fallbacks), approvals, blocked injections, errors. A unit test checks every query uses a metric that really exists.

## Is this a multi-agent system? (likely viva question)
- Yes: several specialised agents with their own role, prompt, tools and output schema — Niche Analyst (M7), Ideator, Gap Analyst, Skeptic (M8), four scorers (M9), Critic (M12) — coordinated by an orchestrator (M3) that runs explicit state machines, runs the scorers **in parallel**, enforces budgets, and stops the Ideator/Skeptic/Critic debate after 3 rounds.
- What makes it safe: agents produce evidence-backed claims and scores; deterministic code (M11) decides the verdict; every claim must cite evidence ids that exist; fetched text is data, never instructions.
