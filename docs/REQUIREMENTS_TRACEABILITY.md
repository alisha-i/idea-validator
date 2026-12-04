# Requirements Traceability Matrix

Every requirement from `Project 1.pdf` (Description, **D**) and `Project_Guide.pdf` (Guide, **G**) is listed here.
Status: ⬜ not started · 🟡 partial · ✅ done (with evidence) · 👤 needs a manual step by me (screenshot, account, GPU run)

Last updated: 2026-11-28 (Days 4–5 work)

**Evidence for Day 1 ✅ rows:** `services/verdict/tests` (62), `services/gateway/tests` (23), `services/orchestrator/tests` (19),
`services/scorer/tests` (13), `services/ui/tests` (9), `scripts/smoke_test.py` (green on real Postgres 16 + Redis 7), kubeconform (26/26 valid).
Notes: U2 uses baseline (non-LLM) agents until M7/M8 land; U8 uses the built-in claim check until the M12 service lands.

**Evidence for Day 2 rows:** `services/tools/tests` (21), `services/scouts/tests` (6), `libs/kbcore/tests` (12, real PostgreSQL + pgvector),
`services/kb/tests` (6), `eval/retrieval` gate (3) — 24 hand-written queries on **2,423 real cards** (GitHub via M5):
hybrid+rerank nDCG@10 0.836 vs keyword 0.774 vs vector 0.771 (DDR-005). M4/M6i stay 🟡 until Hacker News + Reddit data
are collected (blocked from the AI workspace; one command on my machine: `make collect`).

**Evidence for Day 3 rows:** `services/analyst/tests` (7), `services/ideation/tests` (8), `services/validators/tests` (7),
`services/critic/tests` (11), `libs/common/tests` (8, LLM client incl. record/replay), orchestrator agents-mode debate test,
gateway input-rail test; end-to-end on the real KB with all 13 services: niches 24 (6 rising/saturated…), 47 evidence-backed gaps,
Discover in agents mode produced ideas from real complaints (DDR-006). U2/U8 now use the real M7/M8/M12 services.

**Evidence for Day 3b (second platform):** 3,000 Hacker News stories collected through M5 → snapshot 7,305 records →
**5,275 cards on 2 platforms** (23 merged across platforms); retrieval gate re-measured (hybrid nDCG@10 0.827, hybrid+rerank
0.825, recall@5 0.850, DDR-005); smoke test on all services with the real KB: Validate → **PIVOT 67 (evidence gate passed)**,
Discover → 3 ranked ideas with verdicts. 7 real-data bugs fixed, each with a regression test (tools 23, analyst 8, ideation 10).
M4/M6i stay 🟡: they need a **third** source — Product Hunt token on my machine (Reddit API now requires manual approval).

**Evidence for Day 4 rows:** `jobs/finetune` — 324 examples (54 ideas × 6 dimensions) built from the real KB with the runtime
hybrid search and the M9 feature code; teacher draft labels for all 324 (every score level 0–5, 9 abstentions) validated
against the evidence rule; split by idea (37/6/11 ideas); `review` CLI for the ≥ 60 hand checks; chat JSONL byte-identical
to the scorer prompt (test); Kaggle QLoRA notebook (Qwen2.5-1.5B, settings + loss logged, GGUF export); comparison harness
(MAE, within-1, valid JSON, real ids, abstain agreement, latency, cost) — 12 tests. `services/model-server` (llama.cpp) +
`k8s/components/model-server` + `k8s/overlays/local-model` (kubeconform 50/50 valid) + compose profile; scorer model-mode
tests (+2). Ops dashboard (`GET /ops/summary`, UI `/ops`) and niche explorer (`GET /niches`, UI `/niches`) — gateway +5 tests,
UI +4 tests. M10 / G9 are 👤: built, waiting for my hand check and the Kaggle run.

**Evidence for Day 5 rows:** `services/agentops` (10 tests: trace store, index, registry, metrics, dashboard queries,
replay), `jobs/evaluation` (6), `libs/common` +3 (relevance-aware evidence, new risk blockers); every module now has its own
image (16), M13 traces from orchestrator/validators/ideation/critic plus Prometheus scraping all services (A1, A3);
replay → **REPLAY MATCH** on a smoke-test run; evaluation of the whole system on 30 labelled ideas through the API:
agreement 47 % → **57 %**, false GO 7 → **5** after two rule fixes; tuning table + leave-one-out; drift report; Grafana
dashboard + Prometheus (compose profile and K8s, 60 resources kubeconform-valid); Playwright E2E passed against the running
system; report draft `docs/report/REPORT.md`. V13 is 👤 until I confirm the 30 drafted labels.

**Coverage history:** Day 1 → 60 % · Day 2 → 68 % · Day 3 → 75 % · Day 3b → 75 % · Day 4 → 78 % · Day 5 → 83 % (everything left needs my machine, my accounts or my hand check).

<!-- coverage:start -->
**Overall coverage: 83%** of 73 tracked requirements (✅ 48 · 🟡 13 · 👤 12 · ⬜ 0).

| Section | Items | Done | Coverage |
|---|---|---|---|
| A. Rules (D §1.3, G §4–5) | 4 | 1 | 62% |
| B. User stories (D §2) | 11 | 11 | 100% |
| C. Architecture & workflows (D §3) | 6 | 6 | 100% |
| D. Modules (D §4) | 16 | 11 | 84% |
| E. Verdict rules (D §5) | 13 | 12 | 96% |
| F. Guide specifics (G §2–10) | 18 | 7 | 69% |
| G. Submission (D §6) | 5 | 0 | 50% |
<!-- coverage:end -->

## A. Rules (D §1.3, G §4–5)
| ID | Requirement | Where | Verified by | Status |
|---|---|---|---|---|
| R1 | AI-usage log kept (what AI wrote, what I changed, why) | `docs/ai-usage-log.md` | updated each session | 🟡 |
| R2 | Data only via official APIs / allowed pages, robots.txt, rate limits, no private data | `services/tools` (M5), `services/scouts` (M4) | unit tests + DDR | ✅ |
| R3 | Never commit keys/passwords | `.env.example`, `.gitignore`, gitleaks in CI | CI secret scan | 🟡 |
| R4 | Both-member rule → solo with instructor approval; Musfirah reviews PRs | contribution table, GitHub settings | screenshot | 👤 |

## B. User stories (D §2)
| ID | Done when | Where | Verified by | Status |
|---|---|---|---|---|
| U1 | Profile stored, editable, changes later recommendations | gateway `/profile`, UI onboarding | API tests + E2E | ✅ |
| U2 | Discover returns ranked ideas with verdict + reason | orchestrator Discover FSM, UI Discover | behaviour test + screenshot | ✅ |
| U3 | Live agent, tool calls, spend shown as they happen | SSE `/runs/{id}/events`, UI LiveTimeline | component test + screenshot | ✅ |
| U4 | Cost stated, waits before going over budget | orchestrator budget gate, `/runs/{id}/approve`, UI ApprovalModal | behaviour test | ✅ |
| U5 | Only result-changing questions asked, then verdict card | orchestrator intake, `/runs/{id}/answer` | behaviour test | ✅ |
| U6 | Verdict, gates, six scores + evidence links, weights, confidence, stability | M11 output, UI VerdictCard | component test + screenshot | ✅ |
| U7 | What-would-make-GO; applying creates version 2 via engine | M11 `/whatif`, gateway `/ideas/{id}/whatif` | unit + API test | ✅ |
| U8 | Challenge: critic defends or removes claim | M12 `/check`, gateway `/ideas/{id}/challenge` | behaviour test | ✅ |
| U9 | History, versions, compare on six dimensions | gateway `/ideas`, `/versions`, `/compare`, UI | API test + screenshot | ✅ |
| U10 | INSUFFICIENT EVIDENCE says what was missing, no guess | M11 `missing[]`, UI | unit test + screenshot | ✅ |
| U* | Same idea → different verdict for different profiles | M11 feasibility gate + weights | unit test | ✅ |

## C. Architecture & workflows (D §3)
| ID | Requirement | Where | Status |
|---|---|---|---|
| A1 | Each module its own container | `services/*/Dockerfile` | ✅ |
| A2 | Scouts reach internet only through M5 | M4→M5 calls, NetworkPolicy | ✅ |
| A3 | Telemetry from every module to M13 | `libs/common` trace client | ✅ |
| A4 | Discover: niches → ideator → gap analyst → skeptic → critic, ≤3 debate rounds, survivors validated | orchestrator | ✅ |
| A5 | Validate: intake → evidence → 4 scorers in parallel → features → verdict → challenge → stability → card | orchestrator | ✅ |
| A6 | Verdict comes from code, not a model | M11 | ✅ |

## D. Modules (D §4)
| ID | Must have | Status |
|---|---|---|
| M1 | Only entrance; chat, live progress, verdict card, approval, history; runtime API URL; login; rate limits; input validation; component tests | 🟡 |
| M2 | Postgres users/profiles/ideas/versions/runs; Redis cache; migrations; cache keys include profile + rubric versions; cache hits visible; layered routes/services/repositories | ✅ |
| M3 | State machines; parallel agents; retries + timeouts; stop at budget and ask; re-run only what changed; every decision traced | ✅ |
| M4 | ≥3 sources; CronJob + on demand; per-source rate limits + failure handling; internet only via M5 | 🟡 |
| M5 | Connectors, allow-list, rate limits, robots.txt, cache, sanitiser, NetworkPolicy | ✅ |
| M6 | Hybrid search + rerank; filters date/source/niche; card ids; freshness + coverage; ≥20 hand-written queries measured | ✅ |
| M6i | Dedupe, chunk, embed, index; repeatable without duplicates; ≥1,500 cards from ≥3 sources | 🟡 |
| M7 | Named niches, monthly time series, rising/flat/saturated, gap list → M8, M9 | ✅ |
| M8 | Ideator/Gap Analyst/Skeptic; limited rounds; ideas cite gap evidence; defeated ideas dropped | ✅ |
| M9 | 4 parallel scorers, own rubric/tools/schema; features + model judgment; evidence ids or abstain | ✅ |
| M10 | Fine-tuned 1–3B LoRA/QLoRA in own container; ≥300 examples, ≥60 hand-checked; hosted fallback; base vs FT vs hosted comparison | 👤 |
| M10t | Data, scripts, documented commands in repo | ✅ |
| M11 | Plain code, deterministic, rules in ConfigMap, unit tests for every gate, threshold edge, sensitivity, what-if | ✅ |
| M12 | Claim check vs evidence; injection defence; input rail; approval above budget | ✅ |
| M13 | Tracing per run; budgets; prompt + rubric registry; eval harness; drift reports; dashboard | ✅ |
| M14 | Protected main + PRs; GH Actions on every PR; Jenkins delivery; one image per module; full K8s with rollout + rollback | 🟡 |

## E. Verdict rules (D §5)
| ID | Rule | Test | Status |
|---|---|---|---|
| V1 | Six dimensions 0–5 with confidence + evidence ids | contracts | ✅ |
| V2 | Evidence gate ≥3 sources on ≥2 platforms → INSUFFICIENT_EVIDENCE | `test_gates.py` | ✅ |
| V3 | Feasibility gate → NO-GO with hours gap | `test_gates.py` | ✅ |
| V4 | Risk gate → NO-GO with blocker named | `test_gates.py` | ✅ |
| V5 | Duplicate gate unless Differentiation ≥3 → NO-GO with product named | `test_gates.py` | ✅ |
| V6 | Weighted score Σ(w×s)/5, presets per goal, weights sum 100 | `test_scoring.py` | ✅ |
| V7 | GO ≥T_go and no floor breach on first five dims; PIVOT names weakest; NO-GO <T_no; T_go 70, T_no 50, floor 1.5 | `test_scoring.py` | ✅ |
| V8 | Confidence = 0.7·mean + 0.3·min(1, sources/5); <0.5 → INSUFFICIENT_EVIDENCE | `test_scoring.py` | ✅ |
| V9 | Challenge: −0.5 score (max −1.0), −0.1 confidence per accepted objection | `test_challenge.py` | ✅ |
| V10 | Sensitivity: weights ±20% shared proportionally + least-confident ±1 → BORDERLINE + what flips | `test_sensitivity.py` | ✅ |
| V11 | What-would-make-GO: smallest change; applying it re-runs scorers + engine → new version | `test_whatif.py` | ✅ |
| V12 | Worked example 70.5 → 69.87 BORDERLINE → 73.5 stable GO | `test_worked_example.py` | ✅ |
| V13 | Thresholds tuned on labelled set; before/after confusion matrix; false GO reported separately | `eval/labelled`, report | 👤 |

## F. Guide specifics (G §2–10)
| ID | Requirement | Status |
|---|---|---|
| G1 | Schemas defined once (Pydantic), every I/O validated, schema files in repo | ✅ |
| G2 | Postgres tables per G Fig. 1; Redis TTL cache | ✅ |
| G3 | All public + internal endpoints of G §3; `/health` + `/ready` everywhere | ✅ |
| G4 | Repo layout G §4.1 | ✅ |
| G5 | Conventional commits, one issue per task, one intentional merge conflict PR | 👤 |
| G6 | Local K8s with NetworkPolicy-enforcing CNI; compose for dev only; `.env.example`; README short command list | 🟡 |
| G7 | Dockerfiles: multi-stage, non-root, pinned, `.dockerignore`, SHA tags, scanned; ≥6 distinct images | 🟡 |
| G8 | Card data snapshot kept | ✅ |
| G9 | Fine-tuning: split by idea, JSONL chat format, settings recorded, merged + quantised, schema-validate → retry → fallback logged; weights not in git | 👤 |
| G10 | Eval table: MAE, within-1, valid JSON %, real evidence ids %, latency, cost; one case FT didn't help | 👤 |
| G11 | Replay command; budgets in orchestrator + tool layer; behaviour tests (invalid JSON, timeout, empty source, poisoned page) with recorded responses | ✅ |
| G12 | GH Actions: lint, types, unit, component, retrieval gate, docker build, image scan, manifest validation — all required | 🟡 |
| G13 | Jenkins: build+tag SHA, push, deploy test cluster, smoke, nightly eval vs baseline; failure stops; SCM polling | 👤 |
| G14 | K8s objects per G §9.1 incl. HPA on gateway, CronJobs, Jobs, ConfigMaps, Secrets, probes, measured requests/limits | 🟡 |
| G15 | NetworkPolicy default deny, DNS, intra-service, internet only for M5; tested both ways | 🟡 |
| G16 | RollingUpdate maxUnavailable 0; rollout undo demonstrated | 👤 |
| G17 | Rubric YAML per dimension with anchors 0–5 and ≥1 example per level | ✅ |
| G18 | ≥3 DDRs, AI-usage log, contribution table (G §11) | 👤 |

## G. Submission (D §6)
| ID | Item | Status |
|---|---|---|
| S1 | GitHub repo link, accessible to markers | 👤 |
| S2 | Report PDF ≤10 pages with all listed sections | 🟡 |
| S3 | All screenshots with captions (list in D §6.3) | 👤 |
| S4 | AI-usage log + ≥3 DDRs | 🟡 |
| S5 | Signed contribution table matching git history | 👤 |
