<div align="center">

# Go / No-Go — Idea Generator & Validator

**An interactive multi-agent system that finds project ideas and tells you GO, PIVOT, NO-GO or INSUFFICIENT EVIDENCE — with every claim linked to its source.**

Built end to end for **CS4032 Software Construction and Development** (FAST-NUCES): web app, multi-agent backend, RAG knowledge base, fine-tuned scoring model, AgenticOps, and a CI/CD pipeline that ships everything to Kubernetes.

[![pr-checks](https://github.com/<your-github-username>/idea-validator/actions/workflows/pr-checks.yml/badge.svg)](https://github.com/<your-github-username>/idea-validator/actions/workflows/pr-checks.yml)
![Python](https://img.shields.io/badge/Python-3.12-1C2430) ![FastAPI](https://img.shields.io/badge/FastAPI-0.115-1C2430) ![React](https://img.shields.io/badge/React-19-1C2430) ![Kubernetes](https://img.shields.io/badge/Kubernetes-minikube%20%2B%20Calico-1C2430) ![Tests](https://img.shields.io/badge/tests-290%2B%20passing-1F8A5B)

<img src="docs/screenshots/ui/04-verdict-card.png" alt="Verdict card in the decision-IDE interface: GO with score, confidence, stability, four gates and six evidence-backed checks" width="860" />

</div>

---

## Why this exists

Choosing a project is guesswork. This system replaces the guess with evidence: it collects real products, launches and complaints from **Hacker News, GitHub and Reddit**, organises them into niches and trends, and then either **discovers** ideas that fit you or **validates** the idea you bring.

The same idea can be a **GO** for a team with 200 free hours and a **NO-GO** for a solo student with 20. Your profile decides.

> **The language model never decides the verdict.** Models produce evidence-backed scores; a deterministic, unit-tested Verdict Engine turns them into the verdict. Same input → same output, every time.

## What you can do

| | Feature | How it works |
|---|---|---|
| U1 | Sign up and save a profile | Skills, hours, team, compute and goal. Editing bumps the profile version, which invalidates cached verdicts |
| U2 | **Discover** ideas | Ideator → Gap Analyst → Skeptic → Critic debate (≤ 3 rounds); survivors are validated and ranked |
| U3 | Watch agents work live | Server-Sent Events stream every step, tool call, model call and dollar spent |
| U4 | Approve expensive steps | Thin evidence + no budget left → the run pauses and states the cost |
| U5 | **Validate** your idea | Asks a question only if the answer can flip the result (value-of-information check) |
| U6 | Read the verdict card | Verdict, 4 gates, 6 scores with evidence links, weights, confidence, stability |
| U7 | "What would make this GO?" | Engine searches for the smallest change; apply it to get version 2 |
| U8 | Challenge a claim | The critic re-checks it against its evidence and defends or removes it |
| U9 | History and compare | Every version kept; two ideas compared on all six dimensions |
| U10 | Honest abstention | INSUFFICIENT EVIDENCE says exactly what was missing — no guessed score |

<table>
<tr>
<td width="50%"><img src="docs/screenshots/ui/06-discover-results.png" alt="Discover results ranked with verdicts" /><br/><sub>Discover: ideas built from gaps in the data, ranked by verdict</sub></td>
<td width="50%"><img src="docs/screenshots/ui/09-ops.png" alt="Ops dashboard" /><br/><sub>Ops: cost per verdict, cache hits, scorer fallbacks, approvals, injections</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/ui/01-profile.png" alt="Profile with live YAML preview and weights" /><br/><sub>Profile: your goal sets the weights; your hours set the feasibility gate</sub></td>
<td><img src="docs/screenshots/ui/07-niches.png" alt="Niche map with trend chart and gaps" /><br/><sub>Niche map: rising / flat / saturated niches with evidence-backed gaps</sub></td>
</tr>
</table>

## Architecture

```mermaid
flowchart LR
  B[Browser] -->|HTTPS| ING[Ingress]
  ING --> UI[M1 Web UI<br/>React + nginx]
  ING -->|/api| GW[M1 API Gateway<br/>auth · rate limits · SSE]
  GW --- PG[(M2 Postgres)]
  GW --- RD[(M2 Redis<br/>cache · events)]
  GW --> OR[M3 Orchestrator<br/>state machines]
  OR --> KB[M6 Knowledge Base<br/>hybrid search + rerank]
  OR --> VA[M9 Validators<br/>4 parallel scorers]
  VA --> SC[M10 Scoring Model<br/>fine-tuned 1–3B]
  OR --> ID[M8 Ideation<br/>ideator · gap analyst · skeptic]
  OR --> CR[M12 Critic & Guardrails]
  OR --> VE[M11 Verdict Engine<br/>plain code, no LLM]
  OR --> AN[M7 Niche & Trend Analyst]
  SCO[M4 Scouts<br/>CronJobs] --> TL[M5 Tool Layer<br/>the only internet exit]
  TL -->|allow-list · robots.txt · sanitiser| NET((Internet))
  ING2[M6i Ingestion jobs] --> KB
  OR -. traces .-> OPS[M13 AgenticOps<br/>traces · replay · registry · evals]
  OPS --> PR[(Prometheus)] --> GF[Grafana dashboard]
  SC --> MS[M10 model server<br/>llama.cpp · GGUF]
```

Every module is its own container. A default-deny **NetworkPolicy** means only M5 can reach the internet.

## How a verdict is decided

1. **Hard gates first** — evidence (≥ 3 sources on ≥ 2 platforms), feasibility (effort ≤ your hours), risk (no legal/safety blocker), duplicate (no same-user clone unless Differentiation ≥ 3). A failed gate decides the verdict.
2. **Confidence** = 0.7 × mean dimension confidence + 0.3 × min(1, sources/5). Below 0.5 → INSUFFICIENT EVIDENCE.
3. **Weighted score** = Σ(weight × score) / 5 → 0–100, with weights from your goal. GO ≥ 70 (no score below the 1.5 floor), PIVOT 50–70, NO-GO < 50.
4. **Challenge** — every critic-accepted objection costs 0.5 points (max 1.0).
5. **Sensitivity** — 14 re-runs (each weight ±20 %, least-certain score ±1). Any flip → BORDERLINE.
6. **What would make this GO** — the smallest change that gives a *stable* GO, evaluated by the engine itself.

The worked example from the brief (70.5 → GO, 69.87 under a weight change → BORDERLINE, 73.5 after a change → stable GO) is a golden unit test.

## Tech stack

| Layer | Choice |
|---|---|
| Frontend | React 19, TypeScript (strict), Vite, Tailwind, Radix, TanStack Query, Zod, SSE |
| Backend | Python 3.12, FastAPI, Pydantic v2 contracts shared by every service, SQLAlchemy 2 (async) + Alembic |
| Data | PostgreSQL 16 (+ pgvector), Redis 7 |
| Agents | Explicit, unit-tested state machines; recorded-response behaviour tests |
| Scoring model | QLoRA fine-tune of a 1–3B model, served with llama.cpp; hosted-model fallback; rubric baseline |
| Quality | pytest + Hypothesis, Vitest + Testing Library, ruff, mypy, kubeconform, Trivy, gitleaks |
| Platform | Docker (one image per module, non-root, SHA tags), GitHub Actions, Jenkins, Kubernetes (minikube + Calico), Kustomize, HPA |
| Ops | M13 trace store + replay, prompt/rubric registry, evaluation harness (K8s Job, nightly Jenkins gate), drift reports (CronJob), Prometheus + Grafana dashboard |
| UI look | "Decision IDE": JetBrains Mono + IBM Plex Sans, editor tabs, status bar, Ctrl/⌘+K, terminal live log, motion (reduced-motion aware) |

## Quick start (local development)

Windows (PowerShell) — full walkthrough with expected output in [`docs/RUN_AND_VERIFY.md`](docs/RUN_AND_VERIFY.md):

```powershell
.\scripts\dev_setup.ps1          # venv + all packages + UI packages + .env with random dev secrets
.\scripts\test_all.ps1           # everything CI runs → ALL CHECKS PASSED
.\scripts\up.ps1                 # whole app in Docker + real snapshot loaded → http://localhost:8080
.\.venv\Scripts\python scripts\smoke_test.py --api http://localhost:8000   # → SMOKE TEST PASSED
```

Linux / macOS / Git Bash:

```bash
cp .env.example .env                       # fill the blanks
docker compose up --build -d               # Postgres, Redis, migrations, all services, UI
docker compose run --rm ingestion import /data/snapshot/raw.jsonl.gz   # load the real-data snapshot into the KB
docker compose exec analyst python -m src.main analyze                  # niches, trends, gaps
python scripts/smoke_test.py --api http://localhost:8000
python scripts/collect_snapshot.py --sources producthunt --limit 800    # fresh data via M5 (keys from .env)
```

Keys (LLM, Product Hunt, Reddit) and the GitHub/PR workflow: [`docs/SETUP_KEYS_AND_GITHUB.md`](docs/SETUP_KEYS_AND_GITHUB.md).

## Deploy on Kubernetes

The cluster used for this project is **minikube with Calico** (Windows, PowerShell):

```powershell
.\scripts\k8s.ps1 up          # minikube profile idea-validator (docker driver, Calico CNI, metrics-server)
.\scripts\k8s.ps1 secret      # app Secret from .env (never committed)
.\scripts\k8s.ps1 images      # compose images tagged with the commit SHA, loaded into the minikube node
.\scripts\k8s.ps1 deploy      # k8s/overlays/minikube: migrations Job, KB snapshot Job, rolling update
.\scripts\k8s.ps1 pods        # all pods running
.\scripts\k8s.ps1 netpol      # proves only M5 (app=tools) can reach the internet
.\scripts\k8s.ps1 rollback    # releases a bad verdict image, shows the stuck rollout, then kubectl rollout undo
.\scripts\k8s.ps1 top         # kubectl top, used to set requests and limits
```

Alternative on Linux/macOS with kind (same manifests, `k8s/overlays/local`):

```bash
./scripts/cluster_up.sh                    # kind + Calico + local registry + ingress-nginx + metrics-server + secrets
./scripts/build_images.sh                  # one image per module, tagged with the commit SHA, pushed to localhost:5001
./scripts/deploy.sh                        # migrations Job, rolling update, waits for every rollout
./scripts/smoke_test.sh                    # end-to-end through the ingress (http://localhost:8088)
./scripts/netpol_test.sh                   # proves only M5 can reach the internet
kubectl -n idea-validator rollout undo deploy/gateway   # rollback
```

Jenkins runs the same steps after every merge, and nightly runs the evaluation Job, which fails the build if verdict
agreement drops or false GOs rise: see `Jenkinsfile`, `scripts/check_eval.sh`, `k8s/jobs/eval-job.yaml`.

## AgenticOps (M13)

```bash
docker compose --profile monitoring up -d                     # Prometheus :9090 + Grafana :3000 ("Idea Validator — AgenticOps")
python scripts/replay.py <run_id> --agentops http://localhost:8090 --verdict http://localhost:8101   # REPLAY MATCH
cd jobs/evaluation
python -m evaluation run --api http://localhost:8000 --agentops http://localhost:8090   # 30 labelled ideas, confusion matrix
python -m evaluation tune ../../eval/results/evaluation/eval_latest.json             # thresholds, before/after, leave-one-out
python -m evaluation drift                                                            # freshness, coverage, verdict shift
python -m evaluation review                                                           # confirm the labelled verdicts by hand
```

## Tests

```bash
pip install -r requirements-dev.txt
(cd services/verdict && pytest)            # 62 tests, 98 % coverage — every gate, threshold edge, sensitivity run, what-if
(cd services/gateway && pytest)            # 23 API/component tests (auth, cache keys, SSE, approvals, what-if, compare)
(cd services/orchestrator && pytest)       # 19 behaviour tests: invalid JSON, timeout, empty source, poisoned page, budgets
(cd services/scorer && pytest)             # 13 tests: evidence rule, schema validation, fallback chain
(cd services/tools && pytest)              # 21 tests: allow-list, robots.txt, rate limits, cache, credentials, sanitiser
(cd services/scouts && pytest)             # 6 tests: every call through M5, per-source failure isolation, retries
export TEST_KB_DSN=postgresql://app:app@localhost:5432/kb_test     # PostgreSQL with pgvector
(cd libs/kbcore && pytest)                 # 12 tests: normalise, merge across platforms, idempotency, hybrid search
(cd services/kb && pytest)                 # 6 tests: search cache, data-version invalidation, filters
(cd services/analyst && pytest)            # 7 tests: clustering, names, trends, gaps (pgvector)
(cd services/ideation && pytest)           # 8 tests: evidence rule, invented ids removed, LLM + baseline
(cd services/validators && pytest)         # 7 tests: 4 parallel scorers, rubric features, abstention, re-score only
(cd services/critic && pytest)             # 11 tests: claim check, poisoned evidence, input rail, approval
(cd libs/common && pytest)                 # 8 tests: LLM client — schema, retry, budget, record/replay
pytest eval/retrieval                      # retrieval quality gate: 24 hand-written queries vs baseline
(cd services/agentops && pytest)           # 10 tests: trace store, run index, registry, metrics, dashboard queries, replay
(cd jobs/finetune && pytest)               # 12 tests: dataset rules, split by idea, prompt identical to serving
(cd jobs/evaluation && pytest)             # 6 tests: confusion/false GO, tuning with the real engine, drift, gate
(cd services/ui && npm test)               # 13 component tests: verdict card, live run, approval, question, ops, palette
(cd services/ui && npm run e2e)            # Playwright: register → profile → validate → verdict card (running system)
```

## Repository layout

```
services/   gateway · orchestrator · verdict · scorer · ui   (+ tools · scouts · kb · analyst · ideation · validators · critic · agentops)
libs/       contracts (shared Pydantic schemas) · common (tracing, events, budgets)
jobs/       ingestion · finetune · evaluation
rubrics/    versioned rubric per dimension (anchors 0–5 with examples)
config/     verdict rules → generated ConfigMap
k8s/        Kustomize base + local (kind) and minikube overlays
eval/       retrieval queries, labelled ideas, results
docs/       decisions (DDRs), AI-usage log, requirements traceability, report, viva notes
```

## Project status

**Days 4–5 (28 Nov 2026):** fine-tuning pipeline (324 examples, teacher labels, Kaggle QLoRA notebook, GGUF model
server), Ops + niche pages, the decision-IDE redesign, M13 AgenticOps (traces, replay, registry, evaluation harness,
drift reports, Grafana), labelled set of 30 ideas: the evaluation found two rule gaps (off-topic evidence counted as
sources, three missing risk blockers) — fixing them raised verdict agreement from 47 % to 57 % and cut false GOs from 7 to 5.
Waiting on me: the hand check of the 66 fine-tuning test labels and the 30 labelled verdicts, the Kaggle run, the cluster run.

**Days 1–3 (27 Nov 2026):** 13 services built and tested (223 tests) — gateway, orchestrator, verdict engine, scorer, tool layer, scouts, ingestion, hybrid-search KB, **niche & trend analyst, ideation agents, parallel validators and the critic** — running on **7,305 real records → 5,275 cards** collected from GitHub and Hacker News through the tool layer (23 products found on both): 29 niches, ~110 evidence-backed gaps; retrieval recall@5 **0.850** (hybrid). A real idea now gets a real verdict (PIVOT 67/100, stability checked with 14 sensitivity runs). Agents use any OpenAI-compatible LLM when configured and deterministic baselines otherwise. Next: Product Hunt as third source, the fine-tuned scoring model (M10) and AgenticOps (M13).

See [`docs/PROJECT_STATE.md`](docs/PROJECT_STATE.md) and the [requirements traceability matrix](docs/REQUIREMENTS_TRACEABILITY.md), which maps every requirement in the brief to its code and its test.

## Responsible data use

Official APIs only, `robots.txt` and rate limits respected, no logins and no private data. Every card keeps its source URL and the verdict card links to it. Fetched text is treated as data, never as instructions.

---

<<<<<<< Updated upstream
<sub>Decision support, not a prediction of success. Built by <b>&lt;your name&gt;</b> as a solo semester project (instructor-approved), with PR reviews by Musfirah.</sub>

**Status:** all modules deployed on Kubernetes
**Status:** final submission build - December 2026
=======
<sub>Decision support, not a prediction of success. Built by <b>Alisha Iqbal</b> as a solo semester project (instructor-approved), with PR reviews by Musfirah.</sub>
>>>>>>> Stashed changes
