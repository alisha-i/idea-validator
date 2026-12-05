# Go / No-Go — Idea Generator with Verdicts
### CS4032 Software Construction and Development — semester project report (draft)

**Author:** Alisha Iqbal (24I-3147) (solo, instructor-approved) · **PR reviewer:** Musfirah · **Repository:** https://github.com/alisha-i/idea-validator · **Date:** December 2026

> Written with an AI assistant from the repository's own results files (see `docs/ai-usage-log.md`). Every number below
> comes from a file in the repo (path given) or from a run on my machine.

---

## 1. Summary and changes from the proposal

Go / No-Go helps a student choose a project. It collects products, launches and complaints from public sources, groups
them into niches and trends, and works in two modes: **Discover** (propose ideas from gaps in the data, debated by an
Ideator, Gap Analyst, Skeptic and Critic) and **Validate** (score a given idea and return GO, PIVOT, NO-GO or
INSUFFICIENT_EVIDENCE with evidence, gates, six scores, weights, confidence, stability and "what would make this GO").
**The language model never decides the verdict**: a deterministic verdict engine (M11) turns evidence-backed scores into it.

What changed from the brief: (1) Reddit's official API now needs manual approval, so the sources are GitHub and Hacker
News, with Product Hunt's official GraphQL API as the third (100 launches, collected through M5). (2) Draft labels for fine-tuning come from a strong hosted
"teacher" model, with my hand check as the ground truth (DDR-007). (3) The project is built by one person; the
contribution table reflects that (§9). (4) `kind` was not available on my laptop, so the cluster runs on
**minikube with Calico** (also allowed by the guide); images are tagged by commit SHA and loaded straight into the
minikube node instead of a registry, and the cluster uses the light embedder (hash + lexical rerank) to fit in 6 GB.

## 2. Modules and architecture

⟨Figure 1: architecture diagram — export the Mermaid chart from README.md as PNG.⟩

| Module | Container | What it does | Tests |
|---|---|---|---|
| M1 Web UI + gateway | `ui`, `gateway` | React "decision IDE"; the only entrance: auth (Argon2, JWT + httpOnly refresh cookie), rate limits, input rail, SSE live progress, OpenAPI | 13 UI + 28 API + Playwright E2E |
| M2 Profile, session, cache | in `gateway` (own layer) | Postgres via Alembic; Redis cache keyed by idea, profile version, rubric set and engine version; cache hits visible | in gateway |
| M3 Orchestrator | `orchestrator` | Validate and Discover as explicit, unit-tested state machines; parallel scorers; budgets; approval pauses | 21 |
| M4 Scouts | `scouts` + CronJobs | Hacker News, GitHub, Reddit, Product Hunt connectors, every call through M5 | 7 |
| M5 Tool layer | `tools` | the only internet exit: allow-list, robots.txt, per-domain limits, cache, prompt-injection sanitiser | 23 |
| M6 / M6i Knowledge base | `kb`, `ingestion` Job | normalise → merge across platforms → chunk (card id kept) → embed → hybrid search + rerank | 6 + 12 |
| M7 Niche & trend analyst | `analyst` | clusters, names, monthly trends, rising/flat/saturated, evidence-backed gaps | 8 |
| M8 Ideation agents | `ideation` | Ideator, Gap Analyst, Skeptic with evidence post-checks | 10 |
| M9 Validators | `validators` | four parallel scorers with rubric features | 7 |
| M10 Scoring model | `scorer`, `model-server` | fine-tuned Qwen2.5-1.5B (GGUF, llama.cpp) → hosted fallback → rubric baseline | 16 |
| M11 Verdict engine | `verdict` | gates, weighted score, confidence, thresholds, challenges, 14-run sensitivity, what-if — plain code | 62 (98 % cov.) |
| M12 Critic & guardrails | `critic` | claim check against evidence, injection defence, input rail, approval rule | 11 |
| M13 AgenticOps | `agentops`, `evaluation` Job/CronJob, Prometheus, Grafana | traces, replay, registry, evaluation, drift, dashboard | 10 + 6 |

16 container images, one per module (+ jobs); 60 Kubernetes resources in the `idea-validator` namespace.

## 3. Verdict design

**Gates first** (a failed gate decides): evidence ≥ 3 independent sources on ≥ 2 platforms; feasibility (estimated hours ≤
hours/week × weeks × team); risk (no legal/safety blocker); duplicate (no same-user clone unless Differentiation ≥ 3).
**Score** = Σ(weightᵢ × scoreᵢ)/5 with goal presets (startup / portfolio / course_project, each summing to 100).
**Confidence** = 0.7 × mean dimension confidence + 0.3 × min(1, sources/5); < 0.5 → INSUFFICIENT_EVIDENCE.
**Thresholds** T_go 70, T_no 50, floor 1.5 on the first five dimensions. **Challenges** −0.5 per accepted objection (max −1.0).
**Sensitivity**: each weight ±20 % (shared proportionally) and the least-confident score ±1 → 14 runs; any flip → BORDERLINE.
**What would make this GO**: smallest single change (0.5 steps), then pairs, that gives a *stable* GO.

**Worked example (golden test, `services/verdict/tests/test_worked_example.py`):** portfolio weights, scores 3.5 / 2.0 /
3.0 / 4.0 / 3.5 / 4.5 → **70.5 GO**; feasibility weight 25 → 20 → **69.87 PIVOT** → card shows **GO, BORDERLINE**;
Competition 2.0 → 3.0 → **73.5**, still ≈ 73.1 under the weight change → **stable GO**.

**Rubrics:** one YAML per dimension (`rubrics/`), anchors for every score 0–5 and a worked example per level, versioned
(`r1`); every verdict records engine, rubric and weight versions.

### Evaluation on the labelled set (D §5.4)
30 labelled ideas with 4 student profiles (`eval/labelled/ideas.yaml`, never used for training). The labels were drafted
by the AI and confirmed by me one by one; I changed 4 of 30 (four GO drafts in crowded spaces → PIVOT, following Guide §10:
a false GO is the worse error). The harness runs the **whole system through the public API**
(`jobs/evaluation`, results in `eval/results/evaluation/`), fast mode (hash embedder, lexical reranker, rubric-baseline
scorer, no LLM).

| Run | Agreement | False GO | Missed GO | Behaviour checks |
|---|---|---|---|---|
| Before (Day 5 morning) | **47 %** | **7** | 6 | 30/30 finished, evidence cited, budget kept, KB searched, trace complete; injection rejected |
| After two rule fixes found by the evaluation | **57 %** | **5** | 6 | all passed |
| Same system verdicts, scored against my **confirmed** labels (4 changed) | **60 %** | **6** | 3 | all passed |

The evaluation exposed two rule gaps: (1) search always returns its top-k, so an idea the knowledge base knows nothing
about ("camel race booking in Rajasthan") still got 12 "sources" and a **GO** — now only evidence sharing ≥ 2 content words
with the idea counts toward the evidence gate (both off-topic ideas → INSUFFICIENT_EVIDENCE); (2) real-money betting,
free streaming of new movies and tracking minors' location passed the risk gate — three blocker rules added.

Confusion matrix after the fixes, against my confirmed labels (rows = reviewer, columns = system;
`eval/results/evaluation/eval_latest.json` + `eval/labelled/ideas.yaml`):

| | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO (7) | 4 | 3 | 0 | 0 |
| PIVOT (14) | 4 | 7 | 3 | 0 |
| NO-GO (7) | 2 | 0 | 5 | 0 |
| INSUFF. (2) | 0 | 0 | 0 | 2 |

Changing four labels from GO to PIVOT raised agreement (57 → 60 %) but also turned one system GO (L30, a GitHub kanban
board) into a **false GO** — the honest effect of judging crowded ideas more strictly. The 6 false GOs are the main weakness:
with the rubric-baseline scorer, competition and differentiation are too generous for crowded spaces.

**Threshold tuning** (`eval/results/evaluation/tuning.md`) with the real engine code, objective = agreement − 2 × false-GO
rate. Raising T_go removes false GOs but also almost every true GO:

| T_go | 65 | 70 | 72.5 | 75 | 77.5 |
|---|---|---|---|---|---|
| agreement | 60 % | 57 % | 53 % | 50 % | 53 % |
| false GO | 5 | 5 | 3 | 2 | 0 |
| missed GO | 5 | 6 | 7 | 9 | 10 |

**Decision:** keep T_go = 70. With the rubric-baseline scorer the demand score is almost always 4–5, so GO and PIVOT are
not separable by a threshold; the fix belongs in scoring (fine-tuned / hosted model), not in the rules. Leave-one-out
agreement of the "best" tuned thresholds is 53 %, i.e. tuning on 30 ideas would mostly fit noise. (The tuning table was
computed before I confirmed the labels; the next step is to re-run the evaluation with the fine-tuned scorer served by the
model-server, `SCORER_MODE=model`, which scores competition and differentiation from the evidence instead of rules.)

## 4. Knowledge base

| | |
|---|---|
| Sources | GitHub REST (repos + issues), Hacker News (Algolia: Show/Ask HN), Product Hunt GraphQL v2 — all through M5 |
| Records → cards | **7,405 raw records** (GitHub 4,305 · Hacker News 3,000 · Product Hunt 100) → **5,275 cards** from the first two sources, ⟨+ Product Hunt cards: `ingestion stats`⟩; 23 products merged across platforms (`data/snapshot/raw.jsonl.gz`) |
| Niches | 29 named niches (20 rising, 6 flat, 3 saturated), evidence-backed gap list (drift report, `eval/results/drift/`) |
| Retrieval quality | 24 hand-written queries (`eval/retrieval/queries.yaml`), CI gate (`eval/retrieval/baseline.json`) |

| Mode (CI models) | Recall@5 | MRR@10 | nDCG@10 |
|---|---|---|---|
| keyword (Postgres FTS) | 0.817 | 0.903 | 0.811 |
| vector (pgvector) | 0.800 | 0.931 | 0.781 |
| hybrid (RRF) | 0.850 | 0.958 | 0.827 |
| hybrid + rerank | 0.850 | 0.897 | 0.825 |

A flaky gate (same code, MRR 0.897 or 0.874 between runs) was traced to missing tie-breakers in the candidate lists; with
chunk-id tie-breaks every run now returns identical results (DDR-005).

## 5. Fine-tuning (M10 / M10t, DDR-007)

**Data:** 54 seed ideas × 6 dimensions = **324 examples** (`jobs/finetune/data/`), evidence from the runtime hybrid search,
features from the M9 code; all score levels 0–5 present; split **by idea** 37 / 6 / 11 (222 / 36 / 66 examples).
Draft labels by a hosted teacher model; **all 66 test labels checked by me**; I changed 5 (three demand scores of 3.0 with no complaints in the evidence, a
risk score that ignored a Slack API dependency, a differentiation score although an existing product already does it). The chat format is generated by the
scorer's own `build_messages`, so training and serving prompts are byte-identical (CI test).
**Training:** QLoRA (Unsloth, 4-bit) on Qwen2.5-1.5B-Instruct, r = 16, α = 16, lr 2e-4, 3 epochs, batch 2 × 4, loss on the
assistant JSON only, on a free T4 GPU (Google Colab — Kaggle's GPU queue did not start that day; the same notebook
runs on both): **8–10 minutes**, train loss 1.28 → 0.35, validation loss 0.733 → 0.641 → 0.639 over the 3 epochs
(`eval/results/finetune/training_log.json`) — the third epoch barely helps, so more epochs would only overfit. I trained
twice (the first runtime was recycled before the GGUF was saved): with seed 3407 both runs gave the same losses to three
decimals and the same test metrics, so the result is reproducible;
merged and quantised to GGUF q4_k_m, served by llama.cpp in its own container; weights in a GitHub Release, not in git.

Comparison on the 66 hand-checked test examples (`eval/results/finetune/comparison.md`):

| Backend | MAE ↓ | within 1 ↑ | valid JSON ↑ | real evidence ids ↑ | abstain agree ↑ | latency p50 | cost / score |
|---|---|---|---|---|---|---|---|
| Rubric baseline (code, no model) | 1.071 | 70 % | 100 % | 100 % | 96 % | 0 ms | $0 |
| Base Qwen2.5-1.5B (no fine-tuning) | 1.987 | 40 % | 65 % | 58 % | 96 % | 2,836 ms | $0 (local) |
| **Fine-tuned Qwen2.5-1.5B (QLoRA, ours)** | **0.825** | **86 %** | **100 %** | **100 %** | 96 % | **1,149 ms** | $0 (local) |
| Hosted, OpenRouter free router (45 tried) | — | — | 4 % | 4 % | 93 % | 4,190 ms | free tier |
| Teacher draft labels (Claude, hosted) | 0.056* | 100 % | 100 % | 100 % | 100 % | — | — |

Fine-tuning did what the guide asks of it: the same 1.5B model went from 65 % valid JSON and 58 % real evidence ids to
100 % / 100 %, its error halved below the rubric baseline (MAE 1.99 → 0.83) and it answers 2.5× faster on the GPU because it stops
writing prose. **Hosted row, honestly:** the free OpenRouter router sent most requests to reasoning models that spent the
300-token budget on hidden reasoning and returned empty content (43 of 45), and the free daily quota ran out, so it has
no MAE — this is exactly the failure the scorer's fallback chain is for. *The teacher row is a hosted model too, but its
error is tiny only because my labels are corrections of its drafts (anchoring bias), so it is not a fair competitor.

**A case where fine-tuning did not help** (`python -m finetune.evaluate worst`): `i21:demand_pain` — my label 1.0, base model
2.0, fine-tuned **3.0**: the fine-tuned model learned the teacher's habit of reading "many similar products" as demand,
while I only count complaints. And `i28:feasibility` — label 4.0, base 4.0, fine-tuned 5.0: feasibility is arithmetic on
hours, which the rubric baseline already does exactly, so a model can only add noise there.

## 6. AgenticOps results (M13)

* **Tracing:** every agent step, tool call, model call and decision is a `TraceRecord` (stdout JSON + M13 trace volume;
  per-run status/cost index in the gateway's `traces_index` table). The verdict engine's full input is traced unclipped.
* **Replay:** `scripts/replay.py <run_id>` re-executes the run's verdict decisions from the recorded scores — no model or
  search is called — and checks the verdict, score and stability are identical. Smoke-test run: **REPLAY MATCH**.
* **Budgets:** cost, tokens, steps and pages per run (M3 and M5); over budget → stop or ask (approval dialog).
* **Registry:** `GET /registry` lists every prompt and rubric with a content hash; verdicts store the versions used.
* **Evaluation harness:** K8s Job, nightly in Jenkins; fails on −5 points agreement, more false GOs, or any failed
  behaviour check (`eval/baseline_eval.json`).
* **Drift report:** CronJob after each ingestion — freshness (newest fetch, share fetched in 30 days), coverage per platform
  and niche status, verdict-distribution shift (total-variation distance > 0.2 flags).
* **Dashboard:** Prometheus + Grafana "Idea Validator — AgenticOps": cost per verdict, latency per agent (p95), cache hit
  rate, scores by backend (fallbacks), approvals, blocked injections, errors. ⟨Screenshot.⟩ The UI's Ops page shows the
  same numbers for one user's runs.

## 7. Platform

**GitHub Actions** on every PR (`main` protected by a ruleset: pull request + 1 approval, no bypass, required checks): ruff, mypy, TypeScript strict (tsc), pytest per service (matrix of 12), Vitest,
fine-tuning and evaluation tests, retrieval gate on pgvector, Docker build per image + import check, **Trivy** (fails on
CRITICAL), kubeconform for both overlays, gitleaks. **Jenkins** (Docker, SCM polling every 2 min): build + tag by commit SHA →
push → deploy (`kustomize edit set image`) → smoke test → nightly evaluation; any failure stops the pipeline.
The image scan earned its place: the first green-looking pipeline failed on **CRITICAL** CVEs — perl in the old
`python:3.12.8-slim` base (fixed with an OS-package upgrade in every image) and PyJWT 2.10.1 in the gateway (CVE-2026-102268,
upgraded to 2.14.0). Jenkins runs in Docker on minikube's network; images are loaded into the node with
`docker save | docker exec … docker load` (no registry on a laptop) and the smoke test goes through `kubectl port-forward`.

**Kubernetes** (minikube + Calico, namespace `idea-validator`, `scripts/k8s.ps1`): Deployments + Services for every module, HPA on the gateway,
a StatefulSet + PVC for Postgres (KB and app data), a PVC for traces, Redis as a cache Deployment, CronJobs (scouts, ingestion, analyst, drift), Jobs (migrations,
snapshot load, evaluation), ConfigMaps (rules generated from `config/verdict.yaml`, budgets, Grafana dashboards),
Secrets, Ingress, liveness/readiness (and startup for the model) probes, non-root read-only containers, RollingUpdate
with `maxUnavailable: 0`. **NetworkPolicy:** default deny, DNS, intra-namespace, internet egress only for `app=tools`;
`scripts/k8s.ps1 netpol` (and `netpol_test.sh`) proves both directions. Rollback was shown by releasing a
non-existent verdict image: the rollout stalled, `maxUnavailable: 0` kept the old pods serving, and `kubectl rollout undo` restored it.
**Requests/limits** were checked with `kubectl top pods` (metrics-server) on the running cluster after a smoke run.
Measured idle use is far below the requests; I kept the requests because they were sized for the production embedder
(kb loads bge-small + the cross-encoder, ~600 MB) and for the evaluation load, and the whole system still fits a 6 GB node
(~4.2 GiB, 0.53 CPU used in total). Honest limit: measured at idle, not under sustained load.

| Pod | Measured memory | Request / limit | Measured CPU |
|---|---|---|---|
| gateway (×2) | 76–91 Mi | 192 / 512 Mi | 3m |
| orchestrator | 73 Mi | 192 / 512 Mi | 3m |
| kb | 54 Mi (hash embedder) | 768 / 1536 Mi | 3m |
| analyst | 53 Mi | 256 / 768 Mi | 3m |
| postgres | 133 Mi | 256 Mi / 1 Gi | 14m |
| verdict (×2) | 44–67 Mi | 96 / 256 Mi | 3m |
| scorer · tools · scouts · ideation · validators · critic · agentops | 44–72 Mi | 96–128 / 256–512 Mi | 2–3m |
| redis | 11 Mi | 64 / 256 Mi | 9m |
| ui (×2) | 7 Mi | 32 / 128 Mi | 1m |

## 8. Known limits and next steps

* Without an LLM key the agents use deterministic baselines: Discover titles are rough and demand scores are flat — the
  evaluation shows this directly. Next: evaluate with the fine-tuned scorer and a hosted LLM for M8/M9.
* Product Hunt adds only 100 launches (API rate limits); most evidence is still GitHub + Hacker News.
* The laptop cluster uses the light embedder; retrieval numbers in §4 are from CI with the real models.
* The labelled set has 30 ideas — enough to find rule gaps, too small to tune thresholds reliably (leave-one-out).
* Teacher-drafted labels anchor my hand check; the report states how many I changed.

## 9. Contribution table and AI use

| Member | Role | Work (matches git history) |
|---|---|---|
| Alisha Iqbal (24I-3147) | sole author | all modules, tests, platform, data, evaluation, report |
| Musfirah (24I-3096) | reviewer | reviewed and approved pull requests on the protected `main` branch |

AI use is logged per session in `docs/ai-usage-log.md` (what the AI wrote, what I changed, why); design decisions in
`docs/decisions/DDR-001…008`.

## Appendix — screenshots (one-line captions)
⟨protected main + PR with required checks · merge-conflict PR · green + failing Actions · green + failing Jenkins ·
all pods running · rollout + rollback · NetworkPolicy test · UI: profile, Discover results, verdict card, challenge,
what-if v2, INSUFFICIENT_EVIDENCE (`docs/screenshots/ui/`) · a trace + replay · Grafana dashboard · drift report ·
retrieval result · fine-tuning comparison⟩
