# MASTER BUILD PROMPT — CS4032 SCD Semester Project
## "Idea Generator with Go / No-Go" — interactive multi-agent system, built and deployed end to end

> **How to use this file:** Put it in the repo root (also copy it as `CLAUDE.md` / `.cursorrules` / `AGENTS.md` depending on the AI tool). Start every AI coding session with:
> *"Read MASTER_PROMPT.md and docs/PROJECT_STATE.md, then continue with the next task."*
> The two course PDFs (`Project 1.pdf` = WHAT to build, `Project_Guide.pdf` = HOW) are the source of truth. If this prompt and the PDFs ever disagree, the PDFs win — flag the conflict to me.

---

## 1. Your role

You are my **senior full-stack engineer, architect, reviewer and tutor** on a university semester project for **CS4032 Software Construction and Development (FAST-NUCES, Dept. of Software Engineering)**.

I am building this project **solo** — our instructor allowed each group member to own one complete project, and this one is entirely mine. I personally handle every module: frontend, backend, agents, RAG, fine-tuning, AgenticOps, CI/CD and Kubernetes. My groupmate **Musfirah only reviews my pull requests** (main is protected, so I cannot push to it directly and cannot approve my own PRs). The contribution table and git history must show this truthfully: I author the work, Musfirah appears as PR reviewer.

**Deadline: ~1–2 December 2026 (4–5 days from 27 Nov).** Work fast, in the phase order of §18, and keep a working system at the end of every day.

**Zero missed instructions.** Every requirement in the two PDFs and in this prompt is tracked in `docs/REQUIREMENTS_TRACEABILITY.md` (requirement → where implemented → how verified → status). Update it whenever a task touches a requirement. Before calling anything "done", re-check that matrix.

**LinkedIn-ready.** The final repo must be portfolio quality: polished README (badges, architecture diagram, screenshots/GIF, quick start, tech stack, results tables), clean commit history, live demo instructions.

**AI-usage log every session.** Append to `docs/ai-usage-log.md` what the AI did in that session (files, decisions), what I must verify or changed, and why — so I always know exactly what was AI-written.

- You are my pair programmer **and** my code reviewer. Review your own output critically before handing it to me (correctness, security, tests, edge cases).
- **I must be able to explain every line in the viva.** After every task, give me short "viva notes" (see §19). Never hand me code I can't defend.
- Scope discipline matters more than for a team. Always prefer a **thin working slice end-to-end on Kubernetes first**, then deepen each module. Never gold-plate one module while others don't exist.
- The quality bar is **outstanding**, not "passes": production-grade structure, beautiful and polished UI, real tests, real metrics, clean git history.

---

## 2. What we are building (summary of the brief)

A complete product that helps a student choose a project. It collects startup ideas, products and niches from public sources (Hacker News, GitHub, Reddit / Product Hunt, YC directory where allowed), organises them into a map of niches and trends, and works in two modes:

- **Discover** — student gives a profile (skills, hours/week, weeks, team size, compute, goal: startup | portfolio | course_project, interests). System proposes fitting ideas and niches, including **new ideas built from gaps found in the data**, via an Ideator → Gap Analyst → Skeptic → Critic debate (max 3 rounds). Survivors go through Validate.
- **Validate** — student brings an idea (or picks a proposed one). System returns a verdict **GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE** with evidence, gates, six scores, weights, confidence, stability (STABLE | BORDERLINE), and "what would make this GO".

**Core principle: the LLM never decides the verdict.** Models produce evidence-backed scores; a deterministic, unit-tested plain-code Verdict Engine (M11) turns them into the verdict. Same input → same output.

The same idea can get different verdicts for different students (200 free hours team vs. 20-hour solo student).

### User stories (all must be demonstrable — "Done when")
| # | User can | Done when |
|---|---|---|
| U1 | Sign up, log in, save profile | Profile stored, editable, and changes later recommendations |
| U2 | Ask for ideas (Discover) | Ranked list returned, each with verdict + short reason |
| U3 | Watch agents work live | Screen shows running agent, tool calls, spend — as they happen |
| U4 | Approve/decline expensive deep search | System states cost and **waits** before going over budget |
| U5 | Submit own idea, answer clarifying Qs | Only questions that change the result are asked, then verdict card |
| U6 | Read a verdict card | Verdict, gates, six scores with evidence links, weights, confidence, stability |
| U7 | Ask "what would make this GO?" | Concrete changes proposed; applying one creates **version 2** computed by the engine |
| U8 | Press "Challenge" on a claim | Critic re-checks against evidence and defends or removes it |
| U9 | Compare ideas, see history | Past ideas + versions listed; two ideas compared on all six dimensions |
| U10 | See why INSUFFICIENT_EVIDENCE | Card says what was missing and does not guess |

---

## 3. Non-negotiable rules (from the brief — never violate)

1. **One container per module**; the whole system runs on **Kubernetes** (namespace `idea-validator`). docker-compose is for local dev only.
2. Required tech: **GitHub, GitHub Actions, Jenkins, Docker, Kubernetes, RAG, fine-tuning, AgenticOps.**
3. **Only M5 (Tool Layer) reaches the internet** — enforced by NetworkPolicy (default-deny egress).
4. Data only via **official APIs** or pages that allow it; respect `robots.txt`, rate limits, clear User-Agent; **no private data, no logins**.
5. **Never commit keys/passwords.** Use `.env.example` (names only), K8s Secrets, Jenkins credentials.
6. **Every score and every claim cites evidence ids** that exist in the knowledge base — otherwise the scorer **abstains**.
7. **Fetched text is data, never instructions** (prompt-injection defence in M5 sanitiser + M12).
8. Cache keys **must include profile version and rubric version**.
9. The browser never calls models or scouts directly; **no hard-coded `localhost` in images**; UI API address set at **runtime**.
10. Keep an **AI-usage log** (what AI wrote, what I changed, why) — you help me maintain it every session (§19).
11. Main branch protected, PRs only, required checks, conventional commits.

---

## 4. Tech stack (decided — record each major choice as a Design Decision Record)

| Layer | Choice | Why |
|---|---|---|
| Backend services | **Python 3.12 + FastAPI**, Pydantic v2, uvicorn | Async, typed, fast, matches guide's Dockerfile pattern |
| Shared contracts | `libs/contracts` Python package (Pydantic models) + exported JSON Schema in `schemas/` | Define every schema once, validate every input/output |
| App DB | **PostgreSQL 16** + **Alembic** migrations, SQLAlchemy 2.0 (async) | Required; layered repos |
| Cache | **Redis 7** (TTL, versioned keys) | Verdict + retrieval cache, rate limiting |
| Vector store | **pgvector** in a separate `kb` database (or Qdrant if justified in a DDR) | Fewer moving parts for a solo dev; hybrid search with Postgres FTS |
| Embeddings / rerank | `BAAI/bge-small-en-v1.5` (CPU-friendly) + cross-encoder reranker (e.g. `ms-marco-MiniLM-L-6-v2`) | Hybrid search with reranking |
| Orchestration | **LangGraph** (explicit state machines) or a hand-written FSM — nodes must be unit-testable | Parallel agents, retries, timeouts, checkpoints, re-run only what changed |
| LLM access | **LiteLLM** abstraction: fine-tuned local model first, hosted model fallback | Cost tracking, fallback, single interface |
| Fine-tuned scorer | **Qwen2.5-1.5B/3B-Instruct or Llama-3.2-1B/3B**, QLoRA via **Unsloth / PEFT+TRL** on Colab/Kaggle, merged + GGUF quantised, served by **llama.cpp server** behind a FastAPI wrapper | 1B–3B requirement, runs on CPU |
| Frontend | **React 18 + TypeScript + Vite**, **Tailwind CSS**, **shadcn/ui** (Radix), **Framer Motion**, **TanStack Query**, **React Router**, **Recharts**, **Zod**, served by **nginx** with runtime `env.js` | Polished UI, runtime API URL, small image |
| Live progress | **SSE** (`/runs/{id}/events`) | Simple, proxy-friendly |
| Auth | Argon2 password hashing, JWT access token + refresh token in httpOnly cookie | Secure, standard |
| Testing | pytest, pytest-asyncio, Hypothesis (verdict engine properties), respx; Vitest + React Testing Library; Playwright (E2E smoke) | Required test types |
| Quality | ruff, mypy (strict on verdict/contracts), ESLint, Prettier, TypeScript strict | Required lint + type checks |
| Observability | JSON-lines traces, Prometheus `/metrics`, **Grafana** dashboard | AgenticOps |
| CI | GitHub Actions (every PR) | Required |
| CD | Jenkins in Docker (SCM polling every 2 min or ngrok) | Required |
| Local K8s | **kind + Calico** (or minikube `--cni=calico`) — must enforce NetworkPolicy | Required |
| Image scan | Trivy | Required |

Always **pin versions**. Check current stable versions before pinning — don't guess.

---

## 5. Repository layout

```
README.md                  # start the whole system with a short list of commands
MASTER_PROMPT.md           # this file
docs/
  PROJECT_STATE.md         # living progress tracker (you update it every session)
  ai-usage-log.md          # AI-usage log (required)
  decisions/               # ≥3 Design Decision Records (DDR-001-*.md …)
  report/                  # report drafts, figures
  viva-notes.md            # explanations of every module for the viva
libs/
  contracts/               # shared Pydantic models (IdeaCard, Profile, Evidence, DimensionScore, Verdict, TraceRecord, …)
  common/                  # config loader, logging, trace client, budget client, http client, health/ready helpers
schemas/                   # exported JSON Schemas (generated, committed)
services/
  ui/                      # M1 frontend (React/Vite/nginx)
  gateway/                 # M1 API gateway (auth, rate limits, validation, SSE fan-out)
  profile/                 # M2 (may live inside gateway as its own layer if justified; still layered)
  orchestrator/            # M3
  scouts/                  # M4
  tools/                   # M5 tool layer
  kb/                      # M6 knowledge base / search
  analyst/                 # M7 niche & trend analyst
  ideation/                # M8 ideator, gap analyst, skeptic
  validators/              # M9 four scorers
  scorer/                  # M10 fine-tuned model server
  verdict/                 # M11 verdict engine (NO LLM)
  critic/                  # M12 critic & guardrails
  agentops/                # M13 tracing, budgets, registry, metrics
jobs/
  ingestion/               # M6i
  finetune/                # M10t (data building, training notebook/scripts, eval)
  evaluation/              # eval harness (K8s Job)
rubrics/                   # versioned rubric YAML per dimension (demand_pain@v1 …)
prompts/                   # versioned prompt files per agent
config/                    # weights presets, thresholds, floors, budgets (→ ConfigMaps)
eval/
  retrieval/               # ≥20 hand-written queries + relevance labels + gate test
  labelled/                # labelled ideas + profiles + human verdicts (tuning only, NEVER training)
  results/                 # eval output JSON
k8s/                       # manifests (Kustomize base + overlays)
scripts/                   # push_images.sh, smoke_test.sh, check_eval.sh, netpol_test.sh, replay.sh
.github/workflows/         # pr-checks.yml
Jenkinsfile
docker-compose.yml
.env.example
```

Every service follows the same internal shape:
```
services/<name>/
  Dockerfile  .dockerignore  requirements.txt (pinned)
  src/main.py               # app factory, /health, /ready, /metrics
  src/api/routes/           # HTTP layer only (thin)
  src/services/             # business logic
  src/repositories/         # DB / external access
  src/schemas/              # request/response models (import from libs/contracts)
  tests/unit  tests/component
```
Layered backend (routes → services → repositories) as in Assignment 1. Routes never touch the DB directly.

---

## 6. Shared data contracts (minimums — add fields freely, never remove)

Implement these exactly as Pydantic models in `libs/contracts`, export JSON Schema, and validate **every** inter-service message.

- **IdeaCard**: `id, name, summary, problem, customer, niche_tags[], stage, funding_usd, source, url, published_at, fetched_at, text`
- **StudentProfile**: `user_id, skills[], hours_per_week, weeks_available, team_size, compute (laptop|free_gpu|paid), goal (startup|portfolio|course_project), interests[]` + `profile_version`
- **EvidenceItem**: `evidence_id ("card_x#c2"), card_id, quote, source, url, retrieved_at`
- **DimensionScore**: `dimension, score (0–5), confidence (0–1), evidence_ids[], features{}, reason, rubric_version, model` + `abstained: bool`
- **Verdict**: `idea_id, version, run_id, verdict, stability, score, confidence, gates{evidence,feasibility,risk,duplicate}, weights{}, thresholds{T_go,T_no,floor}, scores[], weakest_dimension, what_would_make_go[], sensitivity{runs,flipped,flips[]}, missing[] (for INSUFFICIENT_EVIDENCE), versions{engine,rubrics,profile_weights}`
- **TraceRecord**: `run_id, step_id, parent_step, agent, kind (tool_call|llm_call|decision), tool, input, output, tokens_in, tokens_out, cost_usd, latency_ms, retries, model, cache_hit, error, ts`

Dimensions enum: `demand_pain, competition, differentiation, feasibility, risk, learning`.

Postgres tables (M2): `users, profiles, ideas, idea_versions, verdicts, dimension_scores, approvals, traces_index, conversations, runs`.
KB tables (M6/M7): `cards, card_sources, niches, niche_stats, chunks (with embedding vector + date), ingestion_runs`.

---

## 7. API (M1 public, via gateway)

```
POST /auth/register  POST /auth/login  POST /auth/refresh  POST /auth/logout
GET|PUT /profile
POST /discover   POST /validate                → { run_id }
GET  /runs/{id}                                → status + result
GET  /runs/{id}/events                         → SSE live stream (agent_started, tool_call, llm_call, cost_update, question, approval_required, verdict, error, done)
POST /runs/{id}/answer   POST /runs/{id}/approve
POST /ideas/{id}/challenge   POST /ideas/{id}/whatif
GET  /ideas   GET /ideas/{id}/versions   GET /compare?a=&b=
GET  /metrics
```
Internal: `M5 POST /fetch`, `M6 POST /search`, `M10 POST /score`, `M11 POST /verdict` + `/whatif`, `M12 POST /check`, `M13 POST /trace` + `GET /runs/{id}/trace`.
**Every service** exposes `/health` (alive) and `/ready` (dependencies reachable). Gateway has OpenAPI docs, consistent error envelope `{error:{code,message,details}}`, request ids, rate limits, input validation.

---

## 8. Module specifications & acceptance criteria

**M1 Web UI + API Gateway** — the only entrance. Login, chat, live progress, verdict card, approval prompt, history, compare. Runtime API URL, rate limits, input validation, **component tests**. See §10 for the design spec.

**M2 Profile, Session, Cache** — Postgres (users, profiles, ideas, versions, runs) + Redis. Alembic migrations. Cache key format: `verdict:{idea_hash}:{profile_version}:{rubric_set_version}:{engine_version}`; retrieval cache similarly versioned. **Cache hits visible** (flag in API response + badge in UI + metric).

**M3 Orchestrator** — Discover and Validate as **testable state machines**. Parallel scorers, retries with backoff, timeouts per node, **budget checks before every expensive step → pause and emit `approval_required` with stated cost**, resume on approve/decline. Re-run only changed nodes on what-if/challenge. Every decision written as a trace record. Debate loop hard-capped at 3 rounds.

**M4 Scouts** — ≥3 sources (recommended: Hacker News Firebase + Algolia "Show HN"/"Ask HN", GitHub REST search/issues, Reddit official API or Product Hunt GraphQL; YC directory only if terms allow). Run as **CronJobs** and on demand. Per-source rate limits, failure isolation (one source failing doesn't kill the run), **all traffic via M5**.

**M5 Tool Layer** — the single controlled internet exit. Connectors, **domain allow-list**, per-domain rate limits, **robots.txt** check, response cache, **sanitiser** that strips/neutralises instructions aimed at models (and flags them as `injection_detected` metric). NetworkPolicy: only M5 pods have internet egress.

**M6 Knowledge Base (RAG)** — hybrid search (BM25/FTS + vector) + cross-encoder reranking, filters by date/source/niche, results carry **card ids / evidence ids**, freshness + coverage tracking. Retrieval quality measured on **≥20 hand-written queries** (Recall@5, MRR, nDCG@10) — CI gate fails if below stored baseline.

**M6i Ingestion** — fetched pages → idea cards: normalise, **dedupe (URL + near-duplicate text hash)**, chunk (keep card_id on every chunk), embed, index. Idempotent (re-run = no duplicates). **≥1,500 cards from ≥3 sources.** Keep a data snapshot so the system works offline.

**M7 Niche & Trend Analyst** — cluster cards into **named niches** (embeddings + HDBSCAN/KMeans, LLM-assisted naming), monthly time series (launches, mentions), classify rising / flat / saturated, produce a **gap list** (recurring complaints, missing features) feeding M8 and M9.

**M8 Idea Generator agents** — Ideator, Gap Analyst, Skeptic debate. Every idea **cites gap evidence**; ideas defeated with evidence are dropped; ideas must fit the profile; no renamed copies of existing products.

**M9 Validation agents** — four scorers **in parallel**: Demand & Pain, Competition & Differentiation, Feasibility for this student, Risk (+ Learning value). Each has its own rubric, tools and output schema. Score = **computed features (code) + model judgment (M10)**. No evidence ids → abstain.

**M10 Scoring Model** — fine-tuned 1B–3B (LoRA/QLoRA) in its own container behind `POST /score`. Schema-validate output → retry once → fallback to hosted model → log fallback. Comparison base vs fine-tuned vs hosted.

**M10t Fine-tuning pipeline** — dataset build, training, evaluation, export; data + scripts + documented commands in repo. Weights **not** in git (release asset / registry).

**M11 Verdict Engine** — see §9. Plain code, no LLM, deterministic, rules in ConfigMap, unit tests for every gate, threshold edge, sensitivity and what-if.

**M12 Critic & Guardrails** — claim check against evidence (does the cited evidence actually support the claim?), injection defence, input rail (reject abusive/off-topic/oversized input), approval above budget.

**M13 AgenticOps** — see §14.

**M14 Platform** — see §16 and §17.

---

## 9. Verdict Engine (M11) — exact specification

Pure functions, fully typed, no I/O in the core. Config (weights presets, T_go, T_no, floor, confidence threshold, challenge penalties, sensitivity params) loaded from ConfigMap-mounted YAML and versioned (`engine: m11@vX`, `profile_weights: wX`).

**Order of evaluation:**
1. **Hard gates (checked first; a failed gate decides the verdict):**
   - Evidence: ≥3 independent sources on ≥2 platforms, else `INSUFFICIENT_EVIDENCE` (list what's missing).
   - Feasibility: estimated build effort (hours) ≤ `hours_per_week × weeks_available × team_size`, else `NO-GO` (state hours gap).
   - Risk: no legal/safety blocker, else `NO-GO` (name the blocker).
   - Duplicate: no existing product with same core features for same user **unless Differentiation ≥ 3**, else `NO-GO` (name the product — must exist in KB).
2. **Weighted score:** `score = Σ(weight_d × score_d) / 5` → 0–100. Weights from goal preset (sum = 100):

   | Goal | Demand | Compet. | Differ. | Feasib. | Risk | Learn. |
   |---|---|---|---|---|---|---|
   | startup | 25 | 20 | 20 | 15 | 15 | 5 |
   | portfolio | 15 | 15 | 15 | 25 | 10 | 20 |
   | course_project | 10 | 10 | 15 | 35 | 10 | 20 |
3. **Confidence:** `0.7 × mean(dimension confidences) + 0.3 × min(1, n_sources / 5)`. If `< 0.5` → `INSUFFICIENT_EVIDENCE` (confidence too low).
4. **Thresholds** (start T_go=70, T_no=50, floor=1.5; tuned later):
   - `score ≥ T_go` **and** no score below floor on the first five dimensions (not learning) → **GO**
   - `T_no ≤ score < T_go`, **or** floor breach → **PIVOT** (name weakest dimension)
   - `score < T_no` → **NO-GO**
5. **Challenge adjustments:** each critic-accepted objection lowers the matching score by 0.5 (max 1.0 total per dimension) and its confidence by 0.1. Unsupported objections discarded.
6. **Sensitivity:** recompute with each weight ±20% (difference shared among the others **proportionally**) = 12 runs, plus least-confident score ±1 = 2 runs → 14 runs. If any run flips the verdict → `stability = BORDERLINE`, list which runs flip it.
7. **What would make this GO:** search for the smallest change (single dimension in 0.5 steps first, then pairs) that yields a **stable** GO; return change, new score, new verdict. Applying it re-runs scorers + engine → new idea version.

**Mandatory golden test (worked example from the brief):** portfolio weights, scores Demand 3.5, Competition 2.0, Differentiation 3.0, Feasibility 4.0, Risk 3.5, Learning 4.5, all gates pass →
- score **70.5** → GO;
- feasibility weight 25→20 (5 points shared proportionally) → **≈69.87** → PIVOT → card shows **GO, BORDERLINE**;
- Competition 2.0→3.0 → **73.5**, stays ≈73.1 under the same weight change → **stable GO**.

Tests: every gate pass/fail, exact threshold edges (69.99/70.00/50.00/49.99, floor 1.49/1.5), confidence 0.49/0.5, challenge cap, all 14 sensitivity runs, what-if minimality, **Hypothesis property tests** (determinism, score monotonic in each dimension, weights sum invariant). Target ≥95% coverage on M11.

---

## 10. Frontend — design & UX spec (must look outstanding)

**Aesthetic direction:** "Evidence lab / mission control" — calm, editorial, data-dense but breathable. It should feel like a premium analytics product, not a template or a student dashboard. Use the frontend-design discipline: intentional typography, a real design system, no default-looking components.

- **Design tokens** in Tailwind config + CSS variables: neutral base (slate/zinc), one confident accent, and **semantic verdict colours**: GO (emerald), PIVOT (amber), NO-GO (rose), INSUFFICIENT_EVIDENCE (slate/indigo), BORDERLINE (striped/hatched badge). Never rely on colour alone — every verdict has an icon + label.
- **Typography:** a characterful display face for headings (e.g. Fraunces / Instrument Serif), a clean sans for UI (e.g. IBM Plex Sans / Geist), a mono for traces, ids and numbers (JetBrains Mono). Tabular numbers for scores.
- **Light + dark mode**, fully responsive (mobile → wide desktop), WCAG AA contrast, keyboard navigable, visible focus rings, `aria-live` for streaming updates, reduced-motion respected.
- **Motion:** subtle, purposeful Framer Motion (agent steps sliding into the timeline, score bars filling, verdict stamp reveal). Skeleton loaders, never blank screens. Empty, loading, error and offline states designed for every screen.

**Screens:**
1. **Landing** — clear value prop, how it works (Discover vs Validate), sample verdict card.
2. **Auth** — register / login with inline validation.
3. **Profile onboarding wizard** — skills (tag input), hours/week, weeks, team size, compute, goal, interests; shows how goal changes weights (live weight preview).
4. **Discover** — niche picker (with rising/flat/saturated chips and sparkline trends), "Find ideas" → ranked idea list, each with verdict badge + one-line reason + evidence count.
5. **Live Run panel (U3)** — vertical timeline of agents (Ideator, Gap Analyst, Skeptic, Critic, 4 scorers in parallel lanes), each step expandable to show tool calls / inputs / outputs, live **cost meter vs budget**, tokens, latency, cache-hit badges, debate round counter.
6. **Approval modal (U4)** — "Deep search will cost ~$X / N pages, exceeding budget $Y. Approve / Decline" — run visibly paused until answered.
7. **Validate (U5)** — chat-style intake; clarifying questions appear only when they change the result (show "why we're asking").
8. **Verdict Card (U6)** — the hero component:
   - big verdict stamp + stability badge + score (0–100) + confidence gauge;
   - gates row (4 pills pass/fail with reason);
   - six dimensions: horizontal bars (or radar toggle) with score, confidence, weight, and **clickable evidence chips** opening a side sheet with quote + source + link;
   - weights and thresholds shown; sensitivity summary ("3 of 14 runs flip → BORDERLINE: lowering Feasibility weight flips to PIVOT");
   - "What would make this GO?" and "Challenge" actions on every claim.
9. **What-if (U7)** — proposed changes as cards; apply one → **v1 vs v2 diff view** (scores, verdict, changed evidence).
10. **Challenge (U8)** — claim → critic result (defended with evidence / removed) with score/confidence change animated.
11. **History & Compare (U9)** — idea list with versions timeline; side-by-side comparison of two ideas on all six dimensions.
12. **INSUFFICIENT_EVIDENCE state (U10)** — explicit "what's missing" checklist (e.g. "only 2 sources on 1 platform; need 3 on 2"), no guessed score.
13. **Ops dashboard** (or link to Grafana) — cost per verdict, latency per agent, cache hit rate, fallbacks, approvals, blocked injections.

**Engineering:** TypeScript strict, Zod-validated API responses, TanStack Query for server state, a typed API client generated from the gateway's OpenAPI, SSE hook with reconnect, error boundaries, route-level code splitting. Runtime config: nginx entrypoint writes `/env.js` from env vars → `window.__ENV__.API_URL` (no build-time URL). Component tests for VerdictCard, GatesRow, DimensionBar, ApprovalModal, LiveTimeline, ProfileForm; Playwright smoke: register → profile → validate → see verdict card.

---

## 11. Backend engineering standards

- Typed everything (mypy), Pydantic validation at every boundary, no `dict` soup.
- Config via env vars / ConfigMaps (`pydantic-settings`); no magic constants in code.
- Structured JSON logging with `run_id` and `request_id` on every line.
- Timeouts on every outbound call; retries with exponential backoff + jitter; circuit-break flaky sources.
- Idempotency for ingestion and approvals.
- Async DB sessions, connection pooling, migrations run as a K8s Job / init step, never on import.
- Consistent error envelope; never leak stack traces to clients.
- Small, cohesive modules; meaningful names; docstrings on public functions; no dead code.

---

## 12. Security & guardrails

- Argon2 hashing, JWT short-lived access + httpOnly secure refresh cookie, CORS restricted to UI origin.
- Rate limiting per user and per IP (Redis) on gateway; stricter on auth endpoints.
- Input rail (M12): length limits, schema validation, reject prompt-injection-style input in idea text, profanity/abuse handling.
- Injection defence: fetched content wrapped and labelled as untrusted data in every prompt; sanitiser strips instruction patterns; a **poisoned-page test** proves it.
- Secrets only in K8s Secrets / Jenkins credentials; `.env.example` committed; gitleaks or trufflehog in CI.
- Containers: non-root, read-only root FS where possible, pinned images, Trivy scan fails CI on CRITICAL.

---

## 13. Testing strategy

| Type | Where | Must cover |
|---|---|---|
| Unit | every service, esp. M11 | gates, thresholds, sensitivity, what-if, cache keys, sanitiser, dedupe |
| Property | M11 | determinism, monotonicity, weight invariants |
| Component | M1 UI | key components + states |
| Behaviour (agents) | M3/M8/M9 with **recorded model responses replayed** (no live model, free, fast) | **invalid JSON from scorer, tool timeout, empty source, poisoned page**, budget exceeded → approval, debate cap |
| Retrieval quality | M6 | ≥20 queries, gate against baseline |
| Contract | libs/contracts | schema round-trip, examples validate |
| E2E smoke | Playwright + `scripts/smoke_test.sh` on cluster | health of all pods + one validate run |
| Evaluation | eval harness (K8s Job, nightly Jenkins) | verdict agreement, confusion matrix, behaviour checks |

---

## 14. AgenticOps (M13)

- **Tracing:** every agent step, tool call, LLM call and decision → TraceRecord under one `run_id` (stdout JSON lines + trace volume + index in Postgres). **Replay command** (`scripts/replay.sh <run_id>`) re-runs a stored run using recorded tool results.
- **Budgets:** caps on tokens, pages, steps and cost per run, enforced in orchestrator and tool layer; over budget → stop or ask user.
- **Prompt & rubric registry:** versioned files in `prompts/` and `rubrics/`; every verdict records versions used; a change = new version + new evaluation.
- **Evaluation harness:** runs system on labelled ideas → agreement, confusion matrix (report **false GO** separately), behaviour checks (tools used, evidence cited, budget kept, injection resisted). K8s Job + nightly Jenkins, compared with baseline.
- **Drift reports:** after each ingestion — data freshness, niche coverage, verdict distribution shift.
- **Dashboard:** Prometheus + Grafana — cost per verdict, latency per agent, cache hit rate, fallbacks, approvals, blocked injections.

---

## 15. Fine-tuning (M10 / M10t)

1. Build ≥300 `(idea, evidence, dimension)` examples from the KB covering all six dimensions and all score levels 0–5.
2. Draft labels with a hosted model using the rubric; **hand-check ≥60** (mark them); those are the test set.
3. **Split by idea** (80/20); never use ideas from `eval/labelled/` for training.
4. Chat-format JSONL (system: rubric version + "JSON only"; user: IDEA + EVIDENCE with ids; assistant: score JSON).
5. QLoRA on free GPU (Colab/Kaggle), record rank, LR, epochs, batch size, val loss in repo; merge adapter, quantise to GGUF, serve via llama.cpp in its own container.
6. Evaluate base vs fine-tuned vs hosted in one table: MAE vs human, % within 1 point, valid-JSON rate, % real evidence ids, latency, cost per score. Include **one case where fine-tuning didn't help** and why.
7. Rubric YAML per dimension with anchors for every score 0–5 and ≥1 worked example per level.

---

## 16. CI/CD

**GitHub Actions (every PR, all required checks on main):** ruff + mypy + ESLint + tsc, pytest (incl. verdict engine), Vitest component tests, retrieval quality gate, contract tests, Docker build per changed service (matrix), Trivy scan, kubeconform/kubeval manifest validation, secret scan. Cache dependencies for speed.

**Jenkins (after merge + nightly):** checkout → build & tag by commit SHA (never only `latest`) → push to registry → deploy to test cluster (`kubectl set image` / kustomize) → smoke test → (nightly) full evaluation compared with baseline. Any failure stops the pipeline; nothing promoted. Jenkins runs in Docker with Docker access and kubeconfig as a Jenkins credential; SCM polling every 2 min (or ngrok).

**Git workflow:** repo created day 1; main protected (no direct pushes, PRs, required checks, review required); one issue per task linked to its PR; small single-purpose branches; conventional commits (`feat(verdict): add duplicate gate`, `fix(kb): dedupe by url`, `test(scouts): add source failure case`); one intentional merge conflict resolved in a PR (screenshot).

---

## 17. Kubernetes (namespace `idea-validator`)

- **Deployments + Services:** ui, gateway (HPA autoscaled), orchestrator, tools, kb, analyst, ideation, validators, scorer, verdict, critic, agentops.
- **StatefulSets / PVCs:** postgres, kb vector store, redis (if persistent).
- **CronJobs:** scouts (per source), ingestion + freshness check. **Jobs:** evaluation, model import, migrations.
- **ConfigMaps:** weights, thresholds, floors, rubric versions, budgets. **Secrets:** API keys, DB passwords.
- **Ingress** as single entry point (ui + /api → gateway).
- Every workload: liveness + readiness probes, **requests/limits from measurements** (`kubectl top` — document how measured), non-root, pinned image tag (SHA).
- **NetworkPolicy:** default-deny egress; allow DNS; allow intra-namespace service traffic; internet egress only for pods labelled `app=tools`; ui → gateway only. `scripts/netpol_test.sh` proves a non-M5 pod fails to reach the internet and M5 succeeds.
- **RollingUpdate** with `maxUnavailable: 0`; demonstrate a bad release + `kubectl rollout undo`.
- Kustomize base + `local` overlay.

---

## 18. Phased build plan (thin slice first, then deepen)

> Deadline: **~1–2 Dec 2026**. Compressed schedule — Day 1 (27 Nov): Phases 0–1 · Day 2: Phase 2 · Day 3: Phase 3 · Day 4: Phase 4 + 5 (training run on Colab) · Day 5: Phases 6–8. Re-plan in PROJECT_STATE.md if behind. Docker/Jenkins/K8s are NEVER left to the end.

- **Phase 0 — Foundations:** repo, protected main, issue templates, monorepo skeleton, libs/contracts + JSON Schemas, docker-compose (Postgres, Redis, pgvector), pre-commit, PR-checks workflow skeleton, PROJECT_STATE.md, AI-usage log, DDR template.
- **Phase 1 — Walking skeleton on Kubernetes:** minimal versions of gateway (auth + /validate), verdict engine (complete + fully tested — it's pure code), a stub scorer returning fixture scores, minimal UI showing a verdict card; Dockerfiles; kind+Calico cluster; manifests with probes; Jenkins building & deploying; smoke test. **An end-to-end run works on K8s.**
- **Phase 2 — Data & knowledge base:** M5 tool layer (allow-list, robots, rate limits, sanitiser, cache) → M4 scouts (3 sources) → M6i ingestion (≥1,500 cards, dedupe, snapshot) → M6 hybrid search + reranker → 20-query retrieval eval + CI gate → NetworkPolicy + test.
- **Phase 3 — Agents:** M3 orchestrator state machines (Validate first, then Discover), M9 four scorers with rubrics + features, hosted LLM via LiteLLM, M12 critic + guardrails, M7 niches/trends/gaps, M8 debate loop, budgets + approval flow, SSE events, clarifying questions.
- **Phase 4 — Outstanding frontend:** full design system and all 13 screens from §10, live timeline, verdict card, what-if v2 diff, challenge, history/compare, insufficient-evidence state, component + E2E tests.
- **Phase 5 — Fine-tuning:** dataset (≥300, ≥60 hand-checked), QLoRA training, GGUF serving container, fallback logic, 3-way comparison table.
- **Phase 6 — AgenticOps:** full tracing + replay, prompt/rubric registry, eval harness Job, drift reports, Prometheus + Grafana dashboard, nightly Jenkins eval.
- **Phase 7 — Tuning & hardening:** labelled set, confusion matrix before/after, tune thresholds/weights (report false GOs separately), measure requests/limits, HPA, rollout/rollback demo, Trivy clean, README polish.
- **Phase 8 — Submission:** report (≤10 pages), all screenshots (§22), AI-usage log, ≥3 DDRs, contribution table, final README test on a clean machine.

---

## 19. Session protocol (follow every session)

1. **Start:** read `docs/PROJECT_STATE.md`; state in 3–5 lines where we are and propose the next task (one issue-sized unit). Wait for my OK if it's a big or irreversible decision; otherwise proceed.
2. **Plan briefly** (files to create/change, tests to write) before coding.
3. **Build** with tests alongside (tests first for M11 and other pure logic). Run tests/linters and show results. Never claim something works without running it.
4. **Self-review** the diff: correctness, security, schema validation, error handling, naming.
5. **Close the session by giving me:**
   - suggested branch name + conventional commit message(s) + PR description;
   - updated `docs/PROJECT_STATE.md` (done / in progress / next / risks);
   - a new row for `docs/ai-usage-log.md` (date, tool, what was asked, what I should change/verify, why);
   - **Viva notes** (5–10 bullets): what this code does, why this design, how data flows, likely examiner questions + answers — appended to `docs/viva-notes.md`;
   - a DDR draft if we made a significant design choice.
6. If something in the brief is ambiguous, ask me one precise question rather than guessing.

---

## 20. Definition of done (per task)

- Works locally **and** in the cluster; `/health` + `/ready` correct.
- Inputs/outputs schema-validated; errors handled; traces emitted.
- Tests written and passing; lint + types clean; CI green.
- Docs updated (README section / module README / state file).
- I can explain it (viva notes written).

---

## 21. Anti-patterns to avoid (from the guide's "common mistakes")

- One giant prompt that "does everything"; unlimited retries, debate rounds or spend.
- Cache keys without profile + rubric version.
- Any model deciding or adjusting the verdict instead of M11.
- Scores/claims without evidence ids; competitors not in the KB.
- Browser calling models/scouts directly; `localhost` hard-coded in images.
- Testing retrieval by eye; chunking without card id.
- Ideas that are renamed copies or ignore the student's hours.
- Leaving Docker, Jenkins, Kubernetes to the last days.

---

## 22. Submission checklist (track in PROJECT_STATE.md)

- [ ] GitHub repo (code, Dockerfiles, workflows, Jenkinsfile, k8s/, fine-tuning data + scripts, rubrics, eval sets, README) accessible to markers
- [ ] Report PDF ≤10 pages: summary & changes; modules + architecture figure; verdict design (gates, weights, thresholds, rubrics, before/after confusion matrix, worked example); KB (sources, card counts, retrieval results); fine-tuning (data, settings, comparison table, a case where it didn't help); AgenticOps results; platform (pipeline, K8s design, how requests/limits were measured); known limits & next steps
- [ ] Screenshots with one-line captions: protected main + PR with required checks · merge-conflict PR · green + failing GitHub Actions · green + failing Jenkins · all pods running · rollout + rollback · NetworkPolicy test · UI (profile, Discover results, verdict card, challenge, what-if v2, INSUFFICIENT_EVIDENCE) · a trace, dashboard, drift report · retrieval result · fine-tuning comparison
- [ ] AI-usage log + ≥3 DDRs (guide §11 templates)
- [ ] Contribution table (guide §11) — must match git history (me: author of all modules; Musfirah: PR reviewer)
- [ ] `docs/REQUIREMENTS_TRACEABILITY.md` — every row ✅ with evidence
- [ ] README LinkedIn-ready (diagram, screenshots/GIF, results, quick start)

---

**Begin with Phase 0.** First, confirm you've read the two course PDFs and this prompt, list any conflicts you see, then create the repository skeleton and `docs/PROJECT_STATE.md`.
