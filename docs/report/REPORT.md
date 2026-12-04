# Go / No-Go — Idea Generator with Verdicts
### CS4032 Software Construction and Development — semester project report (draft)

**Author:** ⟨your name, roll no.⟩ (solo, instructor-approved) · **PR reviewer:** Musfirah · **Repository:** ⟨GitHub URL⟩ · **Date:** ⟨submission date⟩

> Draft written with an AI assistant from the repository's own results files. Every number below comes from a file in
> the repo (path given). Items marked ⟨…⟩ need a run or a screenshot from my machine before submission.

---

## 1. Summary and changes from the proposal

Go / No-Go helps a student choose a project. It collects products, launches and complaints from public sources, groups
them into niches and trends, and works in two modes: **Discover** (propose ideas from gaps in the data, debated by an
Ideator, Gap Analyst, Skeptic and Critic) and **Validate** (score a given idea and return GO, PIVOT, NO-GO or
INSUFFICIENT_EVIDENCE with evidence, gates, six scores, weights, confidence, stability and "what would make this GO").
**The language model never decides the verdict**: a deterministic verdict engine (M11) turns evidence-backed scores into it.

What changed from the brief: (1) Reddit's official API now needs manual approval, so the sources are GitHub and Hacker
News, with Product Hunt as the third (⟨done / pending⟩). (2) Draft labels for fine-tuning come from a strong hosted
"teacher" model, with my hand check as the ground truth (DDR-007). (3) The project is built by one person; the
contribution table reflects that (§9).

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
30 labelled ideas with 4 student profiles (`eval/labelled/ideas.yaml`, never used for training). ⟨Labels were drafted
by the AI and confirmed by me: N changed.⟩ The harness runs the **whole system through the public API**
(`jobs/evaluation`, results in `eval/results/evaluation/`), fast mode (hash embedder, lexical reranker, rubric-baseline
scorer, no LLM).

| Run | Agreement | False GO | Missed GO | Behaviour checks |
|---|---|---|---|---|
| Before (Day 5 morning) | **47 %** | **7** | 6 | 30/30 finished, evidence cited, budget kept, KB searched, trace complete; injection rejected |
| After two rule fixes found by the evaluation | **57 %** | **5** | 6 | all passed |

The evaluation exposed two rule gaps: (1) search always returns its top-k, so an idea the knowledge base knows nothing
about ("camel race booking in Rajasthan") still got 12 "sources" and a **GO** — now only evidence sharing ≥ 2 content words
with the idea counts toward the evidence gate (both off-topic ideas → INSUFFICIENT_EVIDENCE); (2) real-money betting,
free streaming of new movies and tracking minors' location passed the risk gate — three blocker rules added.

Confusion matrix after the fixes (rows = reviewer, columns = system):

| | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO (11) | 5 | 5 | 1 | 0 |
| PIVOT (10) | 3 | 5 | 2 | 0 |
| NO-GO (7) | 2 | 0 | 5 | 0 |
| INSUFF. (2) | 0 | 0 | 0 | 2 |

**Threshold tuning** (`eval/results/evaluation/tuning.md`) with the real engine code, objective = agreement − 2 × false-GO
rate. Raising T_go removes false GOs but also almost every true GO:

| T_go | 65 | 70 | 72.5 | 75 | 77.5 |
|---|---|---|---|---|---|
| agreement | 60 % | 57 % | 53 % | 50 % | 53 % |
| false GO | 5 | 5 | 3 | 2 | 0 |
| missed GO | 5 | 6 | 7 | 9 | 10 |

**Decision:** keep T_go = 70. With the rubric-baseline scorer the demand score is almost always 4–5, so GO and PIVOT are
not separable by a threshold; the fix belongs in scoring (fine-tuned / hosted model), not in the rules. Leave-one-out
agreement of the "best" tuned thresholds is 53 %, i.e. tuning on 30 ideas would mostly fit noise. ⟨Re-run the evaluation
and tuning with the fine-tuned scorer (SCORER_MODE=model) and my confirmed labels, and report that table here.⟩

## 4. Knowledge base

| | |
|---|---|
| Sources | GitHub REST (repos + issues), Hacker News (Algolia: Show/Ask HN), ⟨Product Hunt GraphQL⟩ — all through M5 |
| Records → cards | 7,305 raw records → **5,275 cards**; 23 products merged across platforms (`data/snapshot/raw.jsonl.gz`) |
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
Draft labels by a hosted teacher model; **66 test labels checked by me** ⟨N changed⟩. The chat format is generated by the
scorer's own `build_messages`, so training and serving prompts are byte-identical (CI test).
**Training:** QLoRA (Unsloth, 4-bit) on Qwen2.5-1.5B-Instruct, r = 16, α = 16, lr 2e-4, 3 epochs, batch 2 × 4, loss on the
assistant JSON only, Kaggle T4 ⟨minutes, final train / val loss from `eval/results/finetune/training_log.json`⟩;
merged and quantised to GGUF q4_k_m, served by llama.cpp in its own container; weights in a GitHub Release, not in git.

⟨Table from `eval/results/finetune/comparison.md`: rubric baseline · base Qwen · fine-tuned · hosted · teacher —
MAE, within 1, valid JSON, real evidence ids, abstain agreement, latency, cost per score.⟩

**A case where fine-tuning did not help:** ⟨from `python -m finetune.evaluate worst`⟩. Expected: feasibility, where the
baseline is exact arithmetic on hours and a model can only add noise.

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

**GitHub Actions** on every PR (all required on `main`): ruff, mypy, TypeScript strict (tsc), pytest per service (matrix of 12), Vitest,
fine-tuning and evaluation tests, retrieval gate on pgvector, Docker build per image + import check, **Trivy** (fails on
CRITICAL), kubeconform for both overlays, gitleaks. **Jenkins** (Docker, SCM polling every 2 min): build + tag by commit SHA →
push → deploy (`kustomize edit set image`) → smoke test → nightly evaluation; any failure stops the pipeline.

**Kubernetes** (kind + Calico, namespace `idea-validator`): Deployments + Services for every module, HPA on the gateway,
a StatefulSet + PVC for Postgres (KB and app data), a PVC for traces, Redis as a cache Deployment, CronJobs (scouts, ingestion, analyst, drift), Jobs (migrations,
snapshot load, evaluation), ConfigMaps (rules generated from `config/verdict.yaml`, budgets, Grafana dashboards),
Secrets, Ingress, liveness/readiness (and startup for the model) probes, non-root read-only containers, RollingUpdate
with `maxUnavailable: 0`. **NetworkPolicy:** default deny, DNS, intra-namespace, internet egress only for `app=tools`;
`scripts/netpol_test.sh` proves both directions.
**Requests/limits:** ⟨measured with `kubectl top pods` under a smoke + evaluation load; table of measured vs set values⟩.

## 8. Known limits and next steps

* Without an LLM key the agents use deterministic baselines: Discover titles are rough and demand scores are flat — the
  evaluation shows this directly. Next: evaluate with the fine-tuned scorer and a hosted LLM for M8/M9.
* Two platforms only until the Product Hunt token is added; ideas whose evidence is all on GitHub fall to
  INSUFFICIENT_EVIDENCE under the ≥ 2-platform gate.
* The labelled set has 30 ideas — enough to find rule gaps, too small to tune thresholds reliably (leave-one-out).
* Teacher-drafted labels anchor my hand check; the report states how many I changed.

## 9. Contribution table and AI use

| Member | Role | Work (matches git history) |
|---|---|---|
| ⟨me⟩ | sole author | all modules, tests, platform, data, evaluation, report |
| Musfirah | reviewer | reviewed and approved pull requests on the protected `main` branch |

AI use is logged per session in `docs/ai-usage-log.md` (what the AI wrote, what I changed, why); design decisions in
`docs/decisions/DDR-001…008`.

## Appendix — screenshots (one-line captions)
⟨protected main + PR with required checks · merge-conflict PR · green + failing Actions · green + failing Jenkins ·
all pods running · rollout + rollback · NetworkPolicy test · UI: profile, Discover results, verdict card, challenge,
what-if v2, INSUFFICIENT_EVIDENCE (`docs/screenshots/ui/`) · a trace + replay · Grafana dashboard · drift report ·
retrieval result · fine-tuning comparison⟩
