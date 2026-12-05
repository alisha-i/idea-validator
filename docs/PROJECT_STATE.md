# Project state

## RESUME HERE - stopped 3:25 pm, Sat 5 Dec (continue tonight)
Done today: 66 fine-tuning labels hand-checked (5 changed) · 30 evaluation labels confirmed (4 changed) · QLoRA run on
Colab (10.4 min, MAE 0.825 vs base 1.987, 100 % valid JSON) + comparison table · confusion matrix vs confirmed labels
(60 %, 6 false GO) · Jenkins in Docker + job `idea-validator` (build #1 ABORTED by the 45-min timeout = failing run) ·
report filled except screenshots/figure · 20 screenshots in `ss/`.
**Not yet committed (on disk):** light Jenkinsfile (120-min timeout, small pip install), `eval/results/finetune/*`,
report + AI log updates -> branch `ci/jenkins-light-install` (commands in chat).
**Next, in order:** 1) push that branch + merge, Jenkins Build Now -> green run screenshot. 2) GGUF: the Colab runtime was recycled, so the .gguf is gone (results files are safe in
`eval/results/finetune/`). Take it from the Kaggle Version #2 output if it ran, otherwise re-run `colab_qlora.ipynb`
(~25 min) and copy `gguf_gguf/` to Google Drive right away -> `models/scorer-q4_k_m.gguf` -> GitHub Release. 3) remaining screenshots (pods, challenge,
ops.metrics, drift). 4) ruleset Active again + required checks. 5) report -> black-and-white PDF (<= 10 pages) +
contribution table signed by Musfirah (24I-3096). 6) final PR approved by Musfirah.

---

## Status at 2:20 am, Sat 5 Dec 2026 (submission ~6 Dec) - read this first
**Done on 4-5 Dec:** third source (Product Hunt, 100 records -> snapshot GitHub 4,305 + HN 3,000 + PH 100) ·
GitHub repo `alisha-i/idea-validator` (public, ~80 commits, ruleset: PR + 1 approval, no bypass) · 8 module PRs +
fix PRs reviewed by Musfirah · merge-conflict PR #9 resolved · failing Actions run (Trivy CRITICAL) and green run after
fixes (trivy-action v0.36.0, base-image `apt-get upgrade`, PyJWT 2.14.0) · Kubernetes on **minikube + Calico**
(`scripts/k8s.ps1`): all pods running, NetworkPolicy test, rollout + rollback, `kubectl top` (~4.2 GiB, 530m CPU).

**Left for 5 Dec, in this order (target 3-4 h):**
1. Fine-tuning: `python -m finetune.review` (66 hand checks) -> `prepare` -> Kaggle run (start early, runs alone) ->
   `evaluate` -> comparison table -> GGUF as GitHub Release asset.
2. Jenkins (while Kaggle runs): adapt Jenkinsfile/scripts from kind to minikube, one green + one failing run.
3. Confirm the 30 labelled verdicts (`python -m evaluation review`) -> re-run evaluation -> confusion matrices.
4. Requests/limits: set from the `kubectl top` measurements; document how they were measured.
5. Report PDF (<= 10 pages, black and white), screenshots with captions, contribution table signed by Musfirah,
   AI-usage log final ("what I changed" column).
6. Ruleset: add required status checks.

---

**Deadline:** ~1–2 Dec 2026 · **Today:** Sat 28 Nov (Days 1–5 done — all code built) · **Coverage of the brief: 83 %** (Day 1: 60 %, Day 2: 68 %, Day 3: 75 %, Day 4: 78 %, Day 5: 83 %) · **Owner:** me (solo, instructor-approved) · **PR reviewer:** Musfirah

## Done (Day 1)
- Monorepo layout (Guide §4.1), shared contracts + runtime libs, master prompt, traceability matrix
- **M11 Verdict Engine** complete: every rule of D §5, 62 tests, golden worked example
- **M1 Gateway + M2** data layer, migrations, cache, SSE, rate limits, all public endpoints of Guide §3
- **M3 Orchestrator** Validate + Discover state machines (baseline agents), approvals, clarifying questions, re-run only what changed
- **M10 Scorer service** with model → hosted → baseline fallback chain (the model itself is Day 4)
- **M1 Web UI** all main screens (U1–U10)
- Rubrics v1, Dockerfiles, compose, K8s manifests, kind + Calico scripts, NetworkPolicy, HPA, GitHub Actions, Jenkinsfile
- E2E smoke test green on real Postgres + Redis

## Done (Day 2 — data and knowledge base)
- **M5 Tool Layer** (allow-list, robots.txt, rate limits, cache, sanitiser, credentials, OAuth) — 21 tests
- **M4 Scouts** for HN, GitHub, Reddit, Product Hunt — all through M5; CronJobs + on-demand deep search — 6 tests
- **M6i ingestion** (normalise → merge across platforms → chunk → embed → index; idempotent) + snapshot export/import
- **M6 KB** hybrid search + rerank, filters, freshness/coverage, cache — 6 + 12 tests on real pgvector
- **Retrieval eval**: 24 queries, hybrid+rerank nDCG@10 0.836 on 2,423 real cards; CI gate
- **Real data:** 2,666 GitHub records → 2,423 cards (`data/snapshot/raw.jsonl.gz`)
- Orchestrator uses the KB + scouts; K8s manifests, compose, CI, Jenkins updated (9 images)

## Done (Day 3b — real data from a second platform, fixes found with it)
- **Hacker News**: 3,000 real stories through M5 → snapshot now **7,305 records → 5,275 cards** on 2 platforms,
  23 cards merged across GitHub + HN. Verdicts now pass the evidence gate: smoke test gives a real **PIVOT 67**.
- Fixes found only with real data: sanitiser false positive ("system prompt" in a product description), idea titles
  over the 120-char limit (HN titles), discussion threads treated as products, repo chores ("broken link in README")
  treated as product gaps, one-word Discover wishes ("edtech") matching finance niches, three ideas from one issue,
  robots.txt blocking the official Reddit OAuth API. Each has a regression test.
- Retrieval re-measured on the bigger corpus (DDR-005) and the CI baseline reset.
- Windows helpers: `scripts/dev_setup.ps1`, `test_all.ps1`, `up.ps1`, `check_llm.py`; `.gitattributes` (LF for
  scripts); `scripts/publish_history.sh` replaces the three day scripts; guides `docs/RUN_AND_VERIFY.md` and
  `docs/SETUP_KEYS_AND_GITHUB.md`.

## Status at end of Fri 27 Nov (on my PC)
- `test_all.ps1` → ALL CHECKS PASSED (226 tests, lint, types, retrieval gate, UI).
- LLM: OpenRouter `openrouter/free` works (`check_llm.py` ✔). Groq/Gemini/GitHub Models not usable (see guide).
- Docker: all 14 services up in fast mode (`EMBEDDER=hash`, `RERANKER=lexical` in `.env`); smoke test passed up to
  Discover (PIVOT 67, what-if, challenge, cache) — re-run after the ping fix to see SMOKE TEST PASSED.
- Fixed tonight: 4 services crashing in Docker (config paths), PowerShell encoding, smoke-test ping, profile-first message.

## Plan written on Fri 27 Nov (items 1–4 still open; item 5 done on Day 4)
1. `docker compose up -d --build ui` → smoke test → SMOKE TEST PASSED.
2. Save profile in the UI → Validate, Discover, History, Compare → screenshots in `docs/screenshots/`.
3. Product Hunt token → collect → import → analyse (third source).
4. GitHub: `publish_history.sh init` → protect main → `publish_history.sh days1-3` → PR → Musfirah reviews → merge.
5. Day 4 work: M10 fine-tuning dataset + Colab notebook; UI ops pages.

## Still open (needs my machine)
- **Third source**: Product Hunt token (instant) → collect → M4 / M6i ✅. Reddit API now needs manual approval
  (since Nov 2025) → request it, but don't depend on it.
- LLM key (OpenRouter free or Ollama; Groq/Gemini/GitHub Models not usable) → `scripts/check_llm.py` → agents use the model instead of baselines.
- Retrieval numbers with production models (`EMBEDDER=bge RERANKER=cross`).
- First Docker build on my PC (`scripts/up.ps1`) — images were never built in the AI workspace.

## Done (Day 3 — agents)
- LLM client + versioned prompt registry + record/replay (budgets and traces on every call)
- **M7** niches (24 on real data), monthly trends, rising/flat/saturated, 47 evidence-backed gaps; CronJob
- **M8** Ideator / Gap Analyst / Skeptic; **M9** four parallel scorers with rubric features + LLM effort estimate;
  **M12** claim check, input rail, approval rule
- Orchestrator: real Discover debate (≤ 3 rounds), Validate via M9, M12 everywhere; gateway input rail
- 13 images, 48 K8s resources, 219 tests

## Done (Day 4 — fine-tuning pipeline, model server, Ops + Niches, UI redesign)
- **M10t** `jobs/finetune`: 54 seed ideas × 6 dimensions = **324 examples** with real KB evidence (runtime hybrid search) and
  M9 features; **teacher draft labels** for all 324 (levels 0–5, 9 abstentions, evidence rule checked); split by idea
  37 / 6 / 11; `review` CLI for my hand check; `prepare` → chat JSONL (byte-identical to the scorer prompt);
  Kaggle QLoRA notebook (Qwen2.5-1.5B, settings + loss logged, GGUF q4_k_m); `evaluate` → comparison table. 12 tests in CI.
- **M10 serving:** `services/model-server` (llama.cpp, pinned `server-b9603`), `k8s/components/model-server`,
  `k8s/overlays/local-model`, compose profile `model`; `build_images.sh` / `deploy.sh` use it when `models/scorer-q4_k_m.gguf`
  exists. Scorer tests for model-first, retry-once and fallback-to-hosted.
- **Ops dashboard** (`GET /ops/summary`, UI `/ops`) and **niche explorer** (`GET /niches`, `/niches/{id}`, UI `/niches`, Discover
  niche picker). Gateway 28 tests, UI 13 tests.
- **Flaky retrieval gate fixed** (pre-existing): ties had no tie-breaker → chunk-id tie-breaks in `kbcore/search.py`;
  now identical results every run, equal to the baseline.
- **UI redesign** ("decision IDE", DDR-004 update): editor shell with tabs, rail, status bar, Ctrl/⌘+K palette, terminal live
  run, compiler-style verdict card, YAML profile preview, smooth motion (reduced-motion aware), dark default + light theme.

## Done (Day 5 — AgenticOps, evaluation, monitoring, E2E, report draft)
- **M13** `services/agentops`: trace store + run index + registry + metrics; `scripts/replay.py` → REPLAY MATCH.
- **Evaluation harness** `jobs/evaluation` + 30-idea labelled set (AI-drafted, to confirm): before 47 % / 7 false GO →
  after two rule fixes 57 % / 5 false GO; tuning table (kept T_go 70, see report); drift report; K8s eval Job + drift
  CronJob; Jenkins nightly gate vs `eval/baseline_eval.json`.
- **Monitoring**: Prometheus + Grafana dashboard (compose profile `monitoring`, K8s manifests).
- **Playwright E2E** passed against the running system; real-data UI screenshots in `docs/screenshots/ui/`.
- **Report draft** `docs/report/REPORT.md` with all numbers; DDR-008.

## Verification at the end of Day 5 (cloud workspace, Sat 28 Nov)
pytest: verdict 62 · gateway 28 · orchestrator 21 · scorer 16 · tools 23 · scouts 7 · kb 6 · analyst 8 · ideation 10 ·
validators 7 · critic 11 · agentops 10 · kbcore 12 · common 15 · finetune 12 · evaluation 6 — all passed (kb/analyst/kbcore
against real PostgreSQL + pgvector) · retrieval gate hybrid_rerank recall@5 = 1.000 · ruff ✔ · mypy ✔ (45 files) ·
UI tsc ✔, vitest 13 ✔, build ✔ · kubeconform overlays local (60) + local-model (62) valid · smoke ✔ · replay MATCH ·
Playwright E2E ✔.

## What is left — all on my side (👤), in order
1. `cd services\ui; npm install` (new packages: motion, fonts, Playwright) → `.\scripts\test_all.ps1` → ALL CHECKS PASSED.
2. `docker compose up -d --build` → app on http://localhost:8080; `docker compose --profile monitoring up -d` → Grafana :3000.
3. Hand checks: `jobs\finetune: python -m finetune.review` (66) and `jobs\evaluation: python -m evaluation review` (30).
4. Kaggle run → comparison table → model server (`jobs/finetune/README.md` §3–5).
5. Re-run the evaluation with my labels (and the fine-tuned scorer) → `python -m evaluation baseline …`.
6. Product Hunt token → third source.
7. Cluster: `cluster_up.sh`, `build_images.sh`, `deploy.sh`, `netpol_test.sh`, rollout + undo, `kubectl top` → limits.
8. GitHub: publish history, protect main, PRs reviewed by Musfirah, merge-conflict PR, failing + green runs (Actions, Jenkins).
9. Fill the ⟨…⟩ in the report, screenshots, contribution table → PDF.

## Plan written on Fri 27 Nov (items 1–4 still open; item 5 done on Day 4)
1. `docker compose up -d --build ui` → smoke test → SMOKE TEST PASSED.
2. Save profile in the UI → Validate, Discover, History, Compare → screenshots in `docs/screenshots/`.
3. Product Hunt token → collect → import → analyse (third source).
4. GitHub: `publish_history.sh init` → protect main → `publish_history.sh days1-3` → PR → Musfirah reviews → merge.
5. Day 4 work: M10 fine-tuning dataset + Colab notebook; UI ops pages.

## Still open (needs my machine)
- **Third source**: Product Hunt token (instant) → collect → M4 / M6i ✅. Reddit API now needs manual approval
  (since Nov 2025) → request it, but don't depend on it.
- LLM key (OpenRouter free or Ollama; Groq/Gemini/GitHub Models not usable) → `scripts/check_llm.py` → agents use the model instead of baselines.
- Retrieval numbers with production models (`EMBEDDER=bge RERANKER=cross`).
- First Docker build on my PC (`scripts/up.ps1`) — images were never built in the AI workspace.

## Done (Day 3 — agents)
- LLM client + versioned prompt registry + record/replay (budgets and traces on every call)
- **M7** niches (24 on real data), monthly trends, rising/flat/saturated, 47 evidence-backed gaps; CronJob
- **M8** Ideator / Gap Analyst / Skeptic; **M9** four parallel scorers with rubric features + LLM effort estimate;
  **M12** claim check, input rail, approval rule
- Orchestrator: real Discover debate (≤ 3 rounds), Validate via M9, M12 everywhere; gateway input rail
- 13 images, 48 K8s resources, 219 tests

## Done (Day 4 — fine-tuning pipeline, model server, Ops + Niches, UI redesign)
- **M10t** `jobs/finetune`: 54 seed ideas × 6 dimensions = **324 examples** with real KB evidence (runtime hybrid search) and
  M9 features; **teacher draft labels** for all 324 (levels 0–5, 9 abstentions, evidence rule checked); split by idea
  37 / 6 / 11; `review` CLI for my hand check; `prepare` → chat JSONL (byte-identical to the scorer prompt);
  Kaggle QLoRA notebook (Qwen2.5-1.5B, settings + loss logged, GGUF q4_k_m); `evaluate` → comparison table. 12 tests in CI.
- **M10 serving:** `services/model-server` (llama.cpp, pinned `server-b9603`), `k8s/components/model-server`,
  `k8s/overlays/local-model`, compose profile `model`; `build_images.sh` / `deploy.sh` use it when `models/scorer-q4_k_m.gguf`
  exists. Scorer tests for model-first, retry-once and fallback-to-hosted.
- **Ops dashboard** (`GET /ops/summary`, UI `/ops`) and **niche explorer** (`GET /niches`, `/niches/{id}`, UI `/niches`, Discover
  niche picker). Gateway 28 tests, UI 13 tests.
- **Flaky retrieval gate fixed** (pre-existing): ties had no tie-breaker → chunk-id tie-breaks in `kbcore/search.py`;
  now identical results every run, equal to the baseline.
- **UI redesign** ("decision IDE", DDR-004 update): editor shell with tabs, rail, status bar, Ctrl/⌘+K palette, terminal live
  run, compiler-style verdict card, YAML profile preview, smooth motion (reduced-motion aware), dark default + light theme.

## Next session, in order (👤 = me)
1. 👤 `cd services\ui; npm install` (new packages), then `.\scripts\test_all.ps1` → ALL CHECKS PASSED.
2. 👤 `docker compose up -d --build ui gateway` → open http://localhost:8080 → look at every page (screenshots for the report).
3. 👤 Hand check: `cd jobs\finetune; python -m finetune.review` (66 examples, ~20 min) → `python -m finetune.prepare`.
4. 👤 Kaggle: upload `jobs/finetune/data/sft/*.jsonl` as dataset `scd-scorer-sft`, import `kaggle_qlora.ipynb`, GPU T4, Run all.
5. 👤 Download outputs → `eval/results/finetune/` + `models/scorer-q4_k_m.gguf` → `finetune.evaluate …` → `table`, `worst`.
6. 👤 `docker compose --profile model up -d --build model-server`, `.env`: `SCORER_MODE=model`, `MODEL_URL=http://model-server:8080`.
7. Still open from before: Product Hunt token (3rd source), GitHub push + protect main + PR with Musfirah.

## Day 5 — AgenticOps, tuning, submission
M13 service (traces, replay, registry, eval harness Job, drift, Grafana), labelled set + confusion matrices, measured requests/limits, screenshots, report, contribution table.

## Steps only I can do (👤)
| When | Step |
|---|---|
| Now | Create the GitHub repo, push, protect `main` (PRs only, required checks, 1 review), add Musfirah as collaborator |
| Now | Install Docker Desktop, kind, kubectl, kustomize; run `./scripts/cluster_up.sh` |
| **Now** | LLM key (OpenRouter / Ollama) → `.env` only → `python scripts/check_llm.py` (docs/SETUP_KEYS_AND_GITHUB.md §A) |
| **Now** | Product Hunt developer token → `.env` → `collect_snapshot.py --sources producthunt` (§B) |
| Now | API keys go only in the shell env / K8s Secret (`cluster_up.sh` reads them) — never in git |
| Day 3 | A hosted LLM key (any OpenAI-compatible API, e.g. Groq / OpenRouter free tier) |
| Day 4 | Hand-check 66 test labels (`finetune.review`), run the Kaggle notebook, copy outputs back, upload the GGUF to a GitHub Release |
| Any day | Intentional merge-conflict PR; failing + green runs in Actions and Jenkins; rollout + rollback; screenshots |

## Risks
- Real data volume (1,500 cards) depends on API access from my machine → mitigated by the snapshot export.
- Fine-tuning needs a GPU session → the scorer already falls back to hosted → baseline, so the system never blocks on it.
- Time: Docker/Jenkins/K8s are already written; first real cluster run should happen on Day 2 morning.

## Git workflow
See `docs/SETUP_KEYS_AND_GITHUB.md` §C: `bash scripts/publish_history.sh init <url>` → protect `main` →
`bash scripts/publish_history.sh days1-3` → PR → Musfirah reviews → merge. Then one branch + PR per piece of work.
