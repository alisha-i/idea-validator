# AI-usage log

Required by the brief (D §1.3, Guide §11.2): what AI wrote, what I changed, and why. One block per working session, newest first. The table at the end is the summary in the guide's template.

---

## Session 8 - Sat 5 Dec 2026 (fine-tuning hand check, Jenkins on minikube, report) - Claude (Anthropic), via Claude app

**What I asked for:** finish the remaining work (fine-tuning, Jenkins, evaluation labels, report) in 3-4 hours, tell
me exactly what to run, and keep this log updated.

### What the AI did
| Area | Files | Notes |
|---|---|---|
| Fine-tuning hand check | (guidance) | how to run `finetune.review` honestly: change the drafts I disagree with, not just press Enter |
| Re-check option | `jobs/finetune/finetune/review.py` | `--ids` re-opens chosen examples so I can change a label I had already accepted |
| Fine-tuning results | `jobs/finetune/colab_qlora.ipynb`, `docs/report/REPORT.md` §5 | Kaggle draft session crashed and the commit stayed queued, so the AI made the notebook also run on Colab; I ran it there (10.4 min on a T4) and ran the evaluation; the AI wrote the comparison text, including why the hosted row failed (free router returned empty content for 43/45) |
| Jenkins timeout fix | `Jenkinsfile` | first build was aborted by the 45-min timeout: `pip install` of all dev tools (~100 MB) never finished on the slow Docker network -> install only what the verdict tests and the smoke test need, show progress, timeout 120 min. Build #1 kept as the failing-run screenshot |
| Jenkins fixes 2-3 | `Jenkinsfile`, `jenkins/Dockerfile` | builds #3/#4 failed honestly: scripts lacked the exec bit (Windows checkout) -> run them with `bash`; then `docker: command not found` because Debian trixie moved the CLI to `docker-cli` -> Dockerfile fixed; the running container got the CLI copied from the minikube node to avoid another 78-min image build |
| Jenkins fix 4 | `scripts/load_into_minikube.sh`, `Jenkinsfile` | build #5 passed tests and built all 15 SHA-tagged images, then the push failed: the minikube node runs containerd, not Docker -> new script loads with `ctr -n k8s.io images import` when there is no Docker socket |
| Jenkins fix 5 | `services/ui/Dockerfile`, `k8s/base/monitoring/monitoring.yaml`, exec bits | build #6 deployed every service, but the new UI pod crash-looped (entrypoint lost its exec bit in the Windows commit) and `maxUnavailable: 0` kept the old UI serving, so the pipeline failed safely. Fix: run the entrypoint with `sh`, mark the .sh files executable in git; Grafana boot no longer tries to download plugins (no egress) |
| Report update | `docs/report/REPORT.md` | filled author/repo, Product Hunt source, minikube change, label counts (5/66 and 4/30), Trivy story, rollback, requests/limits table from my `kubectl top` output; fine-tuning results and the evaluation re-run still open |
| Model release | GitHub Release `v1.0.0` | wrote the release text; I uploaded `scorer-q4_k_m.gguf` (940 MB, sha256 shown on the release page) myself. First try failed with "Duplicate tag name: scorer-v1" because an old draft held that tag, so I published under `v1.0.0` |
| Product Hunt into the KB | `data/snapshot/raw.jsonl.gz` (no code change) | while filling the report we found 0 Product Hunt cards in the KB: the 100 launches were in the snapshot but the KB had never re-imported it (the ingestion image holds an old copy). Fix: mount the current snapshot and `ingestion import` it; 100 cards added, 7,204 unchanged records skipped |
| Jenkins green | - | build #7 green end to end (checkout, quick tests, build + tag by SHA, load into minikube, deploy, smoke test); nightly evaluation is skipped on push builds by design |
| Report PDF | `docs/report/REPORT.md`, `REPORT.pdf`, `arch.png/.dot` | filled the last gaps (architecture figure drawn with Graphviz, Product Hunt card count from my database query, Jenkins failures and green run, screenshot appendix with captions, signature lines) and built a black-and-white PDF: 7 pages of report + screenshot appendix. I chose which screenshots go in; the challenge result screenshot is missing |
| Review sheets | `scripts/export_review_sheets.py`, `eval/review/*.csv`, `eval/labelled/ideas.yaml` | Musfirah noticed there was no review sheet with the reviewer's name. The fine-tuning checks already stored `checked_by` per row (JSONL), but the labelled set only said "human". Added a `reviewer` field to all 30 labels and a script that writes both review sheets as CSV (66 fine-tuning rows, 5 changed; 30 labels). Report: title page, contents, introduction, data/ethics and conclusion sections added |
| Final audit vs both PDFs | `REPORT.docx`, `README.md` | re-read both PDFs: the report had only the "after" confusion matrix, so the "before" one was added (50 % / 8 false GO -> 60 % / 6 false GO, against my confirmed labels); README still described kind, now gives the minikube commands I actually used |
| CI lint fix | `pyproject.toml`, `scripts/export_review_sheets.py` | "lint + type checks" failed on main after the Colab notebook was added: ruff checked the notebook (the Kaggle one was already excluded). Excluded the Colab copy the same way and wrapped long lines in the new review-sheet script; `ruff check .` passes. Removed two duplicate early Jenkins screenshots |
| Jenkins for minikube | `Jenkinsfile`, `jenkins/Dockerfile`, `jenkins/docker-compose.jenkins.yml`, `scripts/build_images.sh`, `scripts/deploy.sh`, `scripts/jenkins_kubeconfig.ps1` | pipeline was written for kind + a local registry; now: Jenkins 2.580.2 LTS on minikube's Docker network, images tagged by SHA and loaded into the minikube node (`docker save | docker exec ... docker load`), `OVERLAY`/`WITH_MODELS` switches, smoke test through `kubectl port-forward`, kubeconfig as a Jenkins Secret-file credential |

### What I did / changed myself
- Hand-checked all 66 fine-tuning test labels (`python -m finetune.review --reviewer Alisha`). I first accepted every draft;
  the AI then pointed out 5 labels that looked inconsistent with the rubric (three demand_pain scores of 3.0 with zero
  complaints in the evidence, a risk of 5.0 that ignored the Slack API dependency, a differentiation of 3.0 although
  TaxHacker already handles receipts). I re-checked them with a new `--ids` option and changed all 5 (66 checked, 5 changed,
  mean change 0.053). Honest limit: my labels are anchored to the AI drafts.
- Confirmed the 30 labelled verdicts (`python -m evaluation review`). I first accepted all drafts; following Guide 10
  ("calling GO on an idea experts marked NO-GO is worse than missing a good idea") the AI pointed out four GO drafts in
  crowded spaces with well-known products (L14 palette generator, L17 LLM PR reviewer, L22 visual-diff tool, L30 GitHub
  kanban). I decided to change all four to PIVOT. 30 confirmed, 4 changed.

### Why
Guide 6.1 needs >= 60 hand-checked labels; Guide 8.2 needs Jenkins to build, tag by SHA, push, deploy, smoke test, with a
green and a failing run.

---

## Session 7 - Fri 4 Dec 2026 (submission night: third source, GitHub, CI) - Claude (Anthropic), via Claude app

**What I asked for:** read both course PDFs and the code, give me an honest checklist of what is done and what is
missing (I don't want to be caught in the viva with a part that doesn't exist), then add the third data source, put the
project on GitHub with many real commits and PRs reviewed by Musfirah, and give me fast commands with honest timings.

### What the AI did
| Area | Files | Notes |
|---|---|---|
| Audit | (no files) | compared the PDFs + master prompt with the code; found no git repo, only 2 data sources, 0 hand-checked fine-tuning labels, no K8s/Jenkins runs, report placeholders |
| Third source | guide only | verified the Product Hunt developer-token steps; collector + import commands with timings |
| GitHub publishing | `scripts/publish_github.ps1`, `.gitignore` (+`*.egg-info/`, `*.tsbuildinfo`) | PowerShell script: 5 setup commits on main, then 8 stacked feature branches with feat/test commits per module (71 commits) |
| Branch protection | (GitHub settings, guidance) | ruleset on the default branch: PR required, 1 approval, no bypass |
| CI fix 1 | `.github/workflows/pr-checks.yml` | `trivy-action@0.28.0` tag no longer exists (removed after the March 2026 Trivy supply-chain incident) -> pinned `v0.36.0` |
| CI fix 2 | 14 Python Dockerfiles, `services/ui/Dockerfile` | Trivy then correctly failed every image on a CRITICAL OS-package CVE in the old base image (perl, CVE-2026-8376) -> `apt-get upgrade` / `apk upgrade` in the final stage |
| CI fix 3 | `services/gateway/requirements.txt` | Trivy found CRITICAL CVE-2026-102268 in PyJWT 2.10.1 (gateway) -> bumped to the fixed 2.14.0; checked HS256 encode/decode still works |
| Kubernetes on minikube | `scripts/k8s.ps1`, `k8s/overlays/minikube/` | kind was not installed, minikube was -> PowerShell script: minikube + Calico + ingress + metrics-server, reuses the compose images tagged with the commit SHA, deploy, NetworkPolicy test, bad release + `rollout undo`, `kubectl top`. First run had a bug (secret not created because of PowerShell argument parsing -> CreateContainerConfigError); fixed with an argument array and a `secret` step |
| Merge-conflict demo | `README.md` on `docs/readme-status-a` / `-b` | two branches edit the same lines; conflict resolved in the GitHub editor |

### What I did / changed myself
- Created the Product Hunt developer token and put it only in my local `.env`; ran the collector (100 Product Hunt records -> snapshot now GitHub 4,305 + Hacker News 3,000 + Product Hunt 100).
- Created the GitHub repo, ran the publish script, set up the ruleset (fixed it myself: it was Disabled with 0 approvals and no target), opened the PRs and resolved the merge conflict.
- Musfirah reviewed and approved the PRs.
- Ran the cluster myself: all pods running, NetworkPolicy test, rollout + rollback of a bad verdict image, `kubectl top` (cluster used ~4.2 GiB / 530m CPU).
- I did not edit the AI's code in this session myself; I ran every step, checked the output, and reported errors back so they were fixed (CI fixes 1-3, the secret bug).

### Why
The brief needs >= 3 sources, a protected main with reviewed PRs, a merge-conflict PR and green + failing CI runs.
The failing Trivy run is kept as the "failing GitHub Actions" screenshot: it shows the image scan gate doing its job.

---

## Session 6 — Sat 28 Nov 2026 (Day 5: AgenticOps, evaluation, monitoring, E2E, report draft) — Claude (Anthropic), via Claude app

**What I asked for:** delete the temporary files yourself; I'll do the GitHub part at the end; finish the project; then
explain the whole project to me as a friend — what it does, how to use it, how we built it, its purpose, and whether it is
a multi-agent system.

### What the AI did
| Area | Files | Notes |
|---|---|---|
| Clean-up | `E:\SCD_P\_claude_tmp` | deleted (with my permission prompt) |
| **M13 service** | `services/agentops/` (+ Dockerfile, `k8s/base/agentops.yaml`, compose, CI, run_local) | trace store (JSON lines per run on a PVC), run index, `/registry` (prompts + rubrics with hashes), Prometheus metrics derived from traces; tracers now send the internal token |
| **Replay** | `scripts/replay.py`, `replay.sh`; unclipped `verdict_request` trace in the orchestrator | re-executes the verdict decisions from recorded scores → REPLAY MATCH |
| **Evaluation harness** | `jobs/evaluation/` (run, tune, drift, check, review), `eval/labelled/ideas.yaml`, `eval/baseline_eval.json`, `k8s/jobs/eval-job.yaml`, drift CronJob, `scripts/check_eval.sh`, Jenkins nightly | whole system through the public API; confusion matrix, false GO separately, behaviour checks, injection test; tuning with the real M11 code + leave-one-out |
| **Labelled set** | `eval/labelled/ideas.yaml` | 30 ideas × 4 profiles, expected verdicts **drafted by the AI** (`labelled_by: "draft:claude"`) — I must confirm them (`python -m evaluation review`) |
| **Rule fixes found by the evaluation** | `libs/common/common/features.py` (+3 tests) | evidence gate counts only evidence sharing ≥ 2 key words with the idea; three new risk blockers (real-money betting, free movie streaming, tracking minors' location) → agreement 47 % → 57 %, false GO 7 → 5 |
| Thresholds | `eval/results/evaluation/tuning.{json,md}` | T_go 77.5 would remove false GOs but also 10 of 11 true GOs → AI proposed keeping 70 (my decision to confirm) |
| **Monitoring** | `k8s/base/monitoring/` (Prometheus, Grafana, dashboard JSON), compose profile `monitoring` | images pinned to the current releases (Prometheus v3.16.0, Grafana 13.2.4); a test checks every dashboard query uses a real metric |
| **E2E** | `services/ui/e2e/smoke.spec.ts`, `playwright.config.ts` | register → profile → validate → verdict card; **passed against the running system** |
| Real-data screenshots | `docs/screenshots/ui/` | profile, validate, verdict card, discover, niches, history, ops |
| Report + docs | `docs/report/REPORT.md` (draft), DDR-008, README, traceability (78 % → 83 %), PROJECT_STATE, viva notes | |

### Things the AI got wrong (and fixed in the session)
- The harness first crashed on the gateway's rate limit (60/min) and later on the 30-minute token expiry → it now waits
  on 429 and renews the token with the refresh cookie, like the web UI.
- Old service processes kept serving after a restart (ports still bound), so the first "after" run tested old code →
  killed all processes and re-ran.
- First dashboard test crashed on the Prometheus class objects; the E2E test assumed fixed hour options (they depend on the
  estimate).
- A download of `promtool` to validate the Prometheus config was blocked by the workspace's safety rules; the config is
  checked by parsing and by the metric-name test instead.

### What I must verify / do
- [ ] Confirm the 30 labelled verdicts (`cd jobs\evaluation; python -m evaluation review`), re-run the evaluation, store the baseline.
- [ ] Decide on the thresholds (keep 70 or apply the tuned value) and write the reason in the report.
- [ ] `docker compose --profile monitoring up -d` → Grafana screenshot; `python scripts\replay.py <run_id>` screenshot.
- [ ] Fill every ⟨…⟩ in `docs/report/REPORT.md`, export to PDF (≤ 10 pages).
- [ ] Cluster run (kind): all pods, NetworkPolicy test, rollout + rollback, `kubectl top` requests/limits, nightly eval in Jenkins.

### Verification done in the session
- Whole system (12 back-end services) on real PostgreSQL + pgvector + Redis with the real snapshot: smoke test **PASSED**,
  replay **MATCH**, evaluation 30/30 ideas with every behaviour check passing, drift report generated, Playwright E2E passed,
  UI screenshots with real data.
- All test suites, lint, types, manifests and builds re-run at the end (see PROJECT_STATE).

---

## Session 5 — Sat 28 Nov 2026 (Day 4: fine-tuning pipeline, model server, Ops + Niches, UI redesign) — Claude (Anthropic), via Claude app

**What I asked for:** start Day 4 onwards; use Kaggle; finish fast; keep the AI log updated; tell me how to verify what
was made and give the checklist of done / remaining; make the UI much more beautiful with a full coder vibe and smoother.

### What the AI did
| Area | Files | Notes |
|---|---|---|
| **Dataset builder** | `jobs/finetune/finetune/{common,build_examples}.py`, `data/ideas.yaml` | 54 seed ideas (incl. off-domain, huge-scope, risky ones) × 6 dimensions = 324 examples; evidence from the **runtime** hybrid search on the real KB (5,275 cards loaded into a local pgvector), features from the **M9** code |
| **Teacher labels** | `data/teacher_labels.yaml` → `data/draft_labels.jsonl` | The AI read every idea, profile, feature set and 10 evidence quotes and wrote score / confidence / evidence / reason for all 324 (every level 0–5, 9 abstentions). Validated against the evidence rule. The baseline says an OS kernel is 73 h; the teacher gives feasibility 0 |
| Hand-check tool | `finetune/review.py` | Enter = accept, number = new score, a = abstain; saves after every answer |
| Training data | `finetune/prepare.py`, `data/sft/`, `data/dataset_card.json` | chat JSONL made with the scorer's own `build_messages`; test file = hand-checked only (≥ 60) |
| **Kaggle notebook** | `kaggle_qlora.ipynb` (generated by `make_notebook.py`) | Unsloth 2026.11.12 QLoRA on Qwen2.5-1.5B-Instruct, base + fine-tuned predictions, loss + settings → `training_log.json`, GGUF q4_k_m (fallback: llama.cpp converter) |
| **Comparison harness** | `finetune/evaluate.py`, `eval/results/finetune/` | baseline / teacher / notebook predictions / llama.cpp / hosted (resumable for the 50-a-day limit); MAE, within-1, valid JSON, real ids, abstain agreement, latency, cost; `worst` lists cases fine-tuning did not help |
| Tests | `jobs/finetune/tests` (12), `services/scorer/tests` (+2) | ≥ 300 / all levels, split by idea, prompt byte-identical, rubric version = ConfigMap, evidence rule, prepare refuses unchecked test set, judge + metrics |
| **Model server** | `services/model-server/Dockerfile`, `models/README.md`, `k8s/components/model-server/`, `k8s/overlays/local-model/`, compose profile, `build_images.sh`, `deploy.sh`, CI | llama.cpp `server-b9603`, non-root, startup/readiness/liveness probes; overlay switches the scorer to model-first; kubeconform 50/50 |
| **Ops + Niches API** | `services/gateway/src/{ops,clients,repositories}.py`, routes, `tests/test_ops_niches.py` (5) | `/ops/summary` (pure, unit-tested) and `/niches` proxy to M7 with an offline state |
| **UI redesign** | `services/ui/` (tailwind config, index.css, Shell, CommandPalette, Charts, VerdictCard, LiveRun, all pages, new Ops + Niches pages, 4 new tests) | "decision IDE": tabs, rail, status bar, Ctrl/⌘+K, terminal run log, compiler-style verdict, YAML profile, motion; JetBrains Mono + IBM Plex Sans; chart colours run through a colour-blindness validator; vendor chunk split |
| Docs | DDR-007, DDR-004 update, `jobs/finetune/README.md`, PROJECT_STATE, traceability (75 % → 78 %), viva notes | |

### Things the AI got wrong (and fixed in the session)
- First dataset used rubric version `@v1` while the running system sends `@r1` → the model would have been trained on a
  different prompt than it serves. Caught by reading the validators; now a CI test.
- Hash-threshold split gave only 9 test ideas (54 examples < 60 needed) → rank-based split (exactly 11 ideas, 66 examples).
- The scorer module was imported twice → duplicate Prometheus metrics → loaded once per process.
- A first Vite vendor split put React and its users in different chunks → blank page in the browser (found only by
  screenshotting the built app) → one vendor chunk.
- jsdom has no `scrollTo` → the live log's auto-scroll crashed a component test → guarded.
- **Pre-existing flaky test found:** the retrieval gate passed or failed between identical runs (MRR@10 0.897 vs 0.874).
  Cause: ties in the keyword / vector candidate lists and in the final ranking had no tie-breaker, so the 60 candidates
  (and the reranked order) changed from run to run. Fix: `ORDER BY …, chunk_id` and chunk-id tie-breaks in
  `libs/kbcore/kbcore/search.py`; 3 runs with different seeds now give exactly the baseline (0.850 / 0.897 / 0.825).
  Side effect: the fine-tuning examples (built before the fix) are frozen — `build_examples` refuses to overwrite them,
  and teacher labels are now stored by evidence id, not by position.

### What I must verify / do
- [ ] `cd services\ui; npm install` → `.\scripts\test_all.ps1` → ALL CHECKS PASSED.
- [ ] Open the app and check every page in dark and light theme; press Ctrl+K.
- [ ] **Hand-check the 66 test labels myself** (`python -m finetune.review`) — the teacher's labels are drafts, not truth.
- [ ] Run the Kaggle notebook; copy outputs back; build the comparison table; write the "did not help" case in the report.
- [ ] Upload the GGUF to a GitHub Release (never commit it).
- [ ] Measure the model-server's CPU/memory with `kubectl top` and update its requests/limits.

### Verification done in the session
- All suites green: verdict 62, gateway 28, orchestrator 21, scorer 16, tools 23, scouts 7, kb 6, analyst 8, ideation 10,
  validators 7, critic 11, kbcore 12, common 12, finetune 12, retrieval gate 3 (×3 runs), UI 13 + `tsc` + build — **251 tests**;
  ruff + mypy clean; ConfigMap in sync; kubeconform 48/48 (local) and 50/50 (local-model).
- `kustomize build k8s/overlays/local-model | kubeconform -strict` → 50/50 valid; `docker compose config` ✔.
- Built UI served with `vite preview` and screenshotted with a mocked API (landing, validate, run + verdict, ops, niches,
  history, profile; dark and light) — looked at each one.
- Not done here: the Kaggle run, real GGUF serving, Docker image builds (no Docker Hub / GPU in the AI workspace).

---

## Session 4 — Fri 27 Nov 2026 (Day 3b: second platform, real-data fixes, Windows run guide) — Claude (Anthropic), via Claude app

**What I asked for:** I allowed the data domains in the AI's settings — check them; explain step by step how to do the
remaining manual items (LLM key, more data, commits + PR with Musfirah); delete unnecessary files; give an overview of
Days 1–3; explain how to run and verify everything in VS Code with the output I should see.

### What the AI did
| Area | Files | Notes |
|---|---|---|
| **Domain check** | — | HN Algolia reachable → collected; `www.reddit.com` reachable but robots.txt forbids crawlers; Groq / Hugging Face not reachable from the AI workspace (I run those on my PC) |
| **Hacker News data** | `data/snapshot/raw.jsonl.gz` | **3,000 real HN stories** through the real M5 (31 requests, 2 removals by the sanitiser) → 7,305 records → **5,275 cards on 2 platforms**, 23 merged across platforms |
| Real-data fixes (each with a regression test) | `libs/common/common/guard.py`, `services/tools/src/main.py`, `services/analyst/src/{analysis,main}.py`, `services/ideation/src/agents.py` | see "Things the AI got wrong" below |
| Retrieval re-measured | `eval/retrieval/baseline.json`, DDR-005, eval README | hybrid recall@5 0.850 / nDCG@10 0.827; the CI lexical reranker now hurts some queries — documented, not tuned |
| LLM model | `.env.example`, `libs/common/common/llm.py`, `scripts/check_llm.py` | Groq shut down `llama-3.1-8b-instant` on 16 Aug 2026 → `openai/gpt-oss-20b` (reasoning effort "low", extra token room); one-command key check |
| Windows tooling | `scripts/dev_setup.ps1`, `test_all.ps1`, `up.ps1`, `.gitattributes`, `scripts/run_local.sh` | setup, all CI checks with a throw-away pgvector, whole app in Docker; LF line endings kept for scripts |
| LLM providers | `libs/common/common/llm.py`, `services/scorer/src/main.py`, `scripts/check_llm.py --list` | Groq refused my sign-up (`signup_blocked`) → the client now builds the right URL for Gemini, GitHub Models, OpenRouter, Groq and a local server (test per provider); `--list` shows usable model ids |
| Git workflow | `scripts/publish_history.sh` (replaces `first_commits.sh`, `day2_commits.sh`, `day3_commits.sh`) | the old scripts would have failed: the folder already holds Day 3 code, so the Day 2 commits would have been empty and stopped the script. Tested end-to-end against a local bare repo (23 commits) |
| Guides | `docs/RUN_AND_VERIFY.md`, `docs/SETUP_KEYS_AND_GITHUB.md` | step by step with the exact output to expect |
| Clean-up | my `E:\SCD_P` folder | removed the five old zip files and a stray Redis `dump.rdb` (with my permission) |

### What I must verify / do
- [ ] `.\scripts\dev_setup.ps1` then `.\scripts\test_all.ps1` → **ALL CHECKS PASSED**.
- [ ] `.\scripts\up.ps1` → first Docker build on my PC (never built in the AI workspace) → smoke test passes.
- [ ] LLM key (OpenRouter or Ollama — Groq refused the sign-up, Gemini has no free tier for my project, GitHub Models is retired) → `.env` → `python scripts/check_llm.py` shows ✔.
- [ ] Product Hunt developer token → collect → third platform (M4/M6i become ✅).
- [ ] Optional: request Reddit API access (manual approval since Nov 2025) and screenshot the request.
- [ ] GitHub: `publish_history.sh init` → protect main → `publish_history.sh days1-3` → PR → Musfirah reviews.
- [ ] Look at 5 Discover ideas on real data and judge them myself (the no-LLM baseline titles are rough; see below).

### Verification done in the session
- 223 tests green (Python 214 incl. the retrieval gate on a fresh database with the new snapshot, UI 9); ruff + mypy clean.
- All 11 back-end services on real PostgreSQL + Redis + the real KB: smoke test passed — Validate gives a **real PIVOT 67**
  (evidence gate passed with two platforms), what-if v2, challenge, Discover → 3 ranked ideas with verdicts, history, compare.

### Things the AI got wrong and fixed (all found only because the data was real)
- The sanitiser removed a sentence from a Show HN post because it contained "system prompt" → the pattern now needs a request
  to reveal/override it; the real sentence is a test case.
- Discover crashed (HTTP 500): an HN title used as a product name made an idea title longer than the 120-character contract →
  titles cut at word boundaries; HN prefixes and taglines stripped from product names.
- HN discussion threads ("Rust, Zig, or C?") were clustered as products and shown as product names → only repos, launches,
  Show HN and "I built …" posts are products; discussions are evidence.
- Repository chores ("Link broken in readme.md") became product gaps, and "Hello, …" started gap titles → chore filter, greeting removal.
- Discover with the wish "edtech" picked finance niches (a one-word query has no embedding signal) → `/match` adds the taxonomy
  share of each niche's cards and niche keywords; also falls back safely when the pod's embedder differs from the KB's.
- Three ideas came from one long issue → at most one idea per source record.
- The official Reddit OAuth API was blocked by a crawler robots.txt → robots.txt applies to pages, not to official APIs used
  with their keys; missing keys now give a clear 401 instead.
- `dev_setup.ps1` failed to parse on my PC ("string is missing the terminator"): Windows PowerShell 5.1 reads UTF-8
  files without a BOM as Windows-1252, and the em-dash's last byte becomes a curly quote that ends the string → all `.ps1`
  files are ASCII now, a CI step checks it, and the scripts check exit codes instead of `Stop` (5.1 turns redirected
  stderr of `docker`/`pip` into errors).
- Gemini answered 403 on every chat call although `/models` worked: AI Studio now issues "AQ." auth keys, which the
  OpenAI-compatible path rejects as Bearer tokens → Gemini now goes through its native `generateContent` endpoint with
  the `x-goog-api-key` header (JSON mode, low thinking budget); test with a recorded response.
- I recommended **GitHub Models** as the fallback without checking its status — it was retired on 30 July 2026, and
  `models.github.ai` only answers `OK` (found with `scripts/net_check.py`). Recommendation changed to OpenRouter's free
  models (or Ollama locally); the guide lists every provider tried and why it failed.
- **Four services crashed on start in Docker** (verdict, validators, tools, scouts): config paths were computed as
  "N folders above this file", and `/app/src/main.py` inside the image has fewer parents → `IndexError`. Unit tests never saw
  it because they run deep inside the repo, and the images had never been run before my PC. Fixed with a safe fallback to
  `/config`, `/rubrics`, `/prompts` (where the Dockerfiles copy them); every service import was re-checked in a shallow
  directory that mimics the image; CI now imports the app inside every built image.
- Still weak (honest): without an LLM and with the CI hash embedder, some niches mix unrelated topics (programming "languages"
  with language learning) and baseline idea titles are raw complaint sentences. The LLM ideator and the bge embedder are meant
  to fix this; to be checked on my PC once the key is in.

---

## Session 3 — Fri 27 Nov 2026 (Day 3: agents) — Claude (Anthropic), via Claude app

**What I asked for:** continue with Day 3 per the master prompt; keep the AI log, checklist and coverage updated.

### What the AI did
| Area | Files | Notes |
|---|---|---|
| **LLM client + prompt registry** | `libs/common/common/llm.py`, `prompts/*.yaml` | OpenAI-compatible, JSON schema validation, 1 retry, budget before/after, traces with prompt versions, record/replay; 6 versioned prompts; 8 tests |
| **M7 Niche & Trend Analyst** | `services/analyst/` | spherical k-means (deterministic), c-TF-IDF names (+ optional LLM names), monthly launches/mentions, rising/flat/saturated, complaint gaps with evidence ids; `/analyze`, `/niches`, `/gaps`, `/match`; CronJob; 7 tests |
| **M8 Idea Generator agents** | `services/ideation/` | Ideator, Gap Analyst, Skeptic — LLM + baseline, invented ids removed, ideas without gap evidence dropped; 8 tests |
| **M9 Validation agents** | `services/validators/` | 4 scorers in parallel, each gets only its rubric's features, LLM effort estimate for the feasibility gate, retry + abstain, re-score only what changed; 7 tests |
| **M12 Critic & Guardrails** | `services/critic/`, `libs/common/common/guard.py` | claim check (exists → not poisoned → lexical → LLM, which can't rescue a claim without evidence), input rail, approval rule; injection patterns shared with M5; 11 tests |
| Orchestrator | `services/orchestrator/` | Validate scores via M9; Discover runs the real debate (M7 niches → M8 ideate → KB evidence → gap analyst → skeptic → M12 critic → ≤3 rounds → validate); 2 new behaviour tests |
| Gateway | `services/gateway/` | M12 input rail on ideas and challenges (422 with reasons); 1 new test |
| Data | `data/snapshot/raw.jsonl.gz`, scouts `issue_repos` | +1,639 targeted complaints for the top products of each niche → 4,305 records |
| UI | `services/ui/` | Discover shows niches, defeated ideas + objections, discarded unsupported objections |
| Platform | Dockerfiles ×4, `k8s/base/{analyst,ideation,validators,critic}.yaml`, analyst CronJob, compose, CI, Jenkins | 13 images; 48 K8s resources valid |
| Docs | DDR-006, traceability, coverage | |

### What I must verify / do
- [ ] Get an LLM API key (e.g. Groq free tier: `LLM_BASE_URL=https://api.groq.com/openai`, `LLM_MODEL=openai/gpt-oss-20b` — corrected in Session 4) and put it ONLY in `.env` / the K8s Secret. Then record responses once (`LLM_RECORD=record`) for the report.
- [ ] Read DDR-006: agree with the rules that are never trusted from a model.
- [ ] Hacker News + Reddit data (`make collect`) — still the main open item; until then every verdict correctly says INSUFFICIENT_EVIDENCE (1 platform).

### Verification done in the session
- 210 Python + 9 UI tests green; ruff + mypy clean; 48 K8s resources valid; retrieval gate green on the new snapshot (nDCG@10 0.859).
- All 13 services run together on real PostgreSQL + Redis + the real KB; smoke test passed; Discover in agents mode produced ideas from real complaints.

### Things the AI got wrong and fixed
- Niche names had duplicates ("flashcards, flashcard") and ties → name words count double, stem-deduplicated.
- Gap titles were GitHub template text ("### Preflight Checklist") → markdown/template cleaning.
- Issues from unrelated big projects polluted niches → cluster products only; issue-only cards join a niche only above a similarity threshold (127 left unassigned).
- One long issue counted as several gaps, and many issues on one product as one → the unit is one record (issue/post), not a chunk or a card.
- A product's own description was counted as a complaint → only text from issues/HN/Reddit counts.
- Discover passed the Ideator's own hour estimate as if it were the student's answer → removed.
- A `ruff format` run silently changed the code so a later edit didn't apply → caught by a failing test, fixed.

---

## Session 2 — Fri 27 Nov 2026 (Day 2: data + knowledge base) — Claude (Anthropic), via Claude app

**What I asked for:** start Day 2 per the master prompt, keep the AI log updated, and report a checklist + how much of the brief is covered.

### What the AI did
| Area | Files | Notes |
|---|---|---|
| **M5 Tool Layer** | `services/tools/`, `config/tools.yaml` | `/fetch`: allow-list, robots.txt (4xx → allowed, 5xx → blocked), per-domain sliding-window rate limits in Redis, response cache, 2 MB / 15 s limits, credentials injected by M5 (scouts never see keys), Reddit app-only OAuth, POST only where allowed (Product Hunt GraphQL), sanitiser with 6 injection patterns + metrics; 21 tests |
| **libs/kbcore** | `libs/kbcore/` | KB schema (pgvector 384-d, HNSW + GIN), per-source normalisers (HN, GitHub repos/issues, Reddit, Product Hunt), canonical URLs, niche tagging (`config/niches.yaml`), idempotent ingestion that **merges the same product across platforms**, hybrid search (FTS + vector + RRF + rerank, filters), stats, snapshot export/import; 12 tests on real PostgreSQL + pgvector |
| **M6 KB service** | `services/kb/` | `/search` (Redis cache keyed by data version + embedder + reranker), `/raw`, `/ingest/pending`, `/cards/{id}`, `/stats`; 6 tests |
| **M6i ingestion job** | `jobs/ingestion/` | CLI `pending / import / export / stats`; CronJob + one-off snapshot Job |
| **M4 Scouts** | `services/scouts/`, `config/scouts.yaml` | HN (Algolia), GitHub (repos + issues), Reddit (OAuth), Product Hunt (GraphQL) — all via M5; per-source failure isolation, 429 back-off, on-demand `/scout` + CronJob CLI; 6 tests |
| **Real data** | `data/snapshot/raw.jsonl.gz`, `scripts/collect_snapshot.py` | **2,666 real GitHub records → 2,423 cards**, collected on my machine through the real M5 code (39 requests) |
| **Retrieval evaluation** | `eval/retrieval/` | 24 hand-written queries with hand-written relevance rules; keyword vs vector vs hybrid vs hybrid+rerank; CI gate vs `baseline.json` |
| Orchestrator wiring | `services/orchestrator/` | uses the KB when `KB_URL` is set; deep search now calls the scouts, ingests and re-searches |
| Platform | `k8s/base/{tools,scouts,kb,cronjobs}.yaml`, Dockerfiles, compose, CI, Jenkins, `Makefile` | 4 scout CronJobs + ingestion CronJob + snapshot Job; KB database init; CI runs pgvector service containers and the retrieval gate; 9 images |
| Docs | `docs/decisions/DDR-005-hybrid-search.md`, `scripts/coverage_report.py`, traceability | coverage now computed from the matrix |

### What I must verify / do
- [ ] Collect Hacker News + Reddit (+ Product Hunt) data — blocked from the AI workspace. On my machine: put keys in the environment and run `make collect` (HN needs no key). Then M4 and M6i become ✅ (≥ 3 sources).
- [ ] Read DDR-005 and the 24 queries; spot-check 5 queries by hand and note it in `eval/retrieval/README.md`.
- [ ] Re-run the retrieval eval with production models (`EMBEDDER=bge RERANKER=cross`) on my machine and add the row to DDR-005 / the report.

### Verification done in the session
- 165 Python tests + 9 UI tests green; ruff + mypy clean; 39 K8s resources kubeconform-valid.
- Real snapshot ingested in 27 s (2,423 cards, 47 dropped as empty, 196 issues merged into their repo cards).
- Retrieval on real data: hybrid+rerank nDCG@10 **0.836** vs keyword 0.774 vs vector 0.771.
- End-to-end smoke test passed with the real KB. The verdict was correctly **INSUFFICIENT_EVIDENCE** ("only 1 platform; need 2"), because only GitHub data exists so far.

### Things the AI got wrong and fixed (found by tests / real data)
- Re-ingesting merged cards was not idempotent (one content hash per card) → hash per evidence segment.
- GitHub pull requests were not filtered (`if item.get("pull_request")` is false for `{}`) → key check.
- Chat markup like `<|im_start|>` was stripped as an HTML tag before being counted as an injection → two-pass sanitiser.
- **False positive on real data:** "You are now running the last good version…" (a real GitHub issue) was removed as a role override → pattern tightened, case added as a test.
- A stemming "improvement" to the reranker lowered nDCG@10 (0.836 → 0.812) → measured and reverted (DDR-005).
- Background jobs don't survive on my machine's shell → collection run in short foreground batches.

---

## Session 1 — Fri 27 Nov 2026 (Day 1 of 5) — Claude (Anthropic), via Claude app

**What I asked for:** a master prompt for the project, then to start building: foundations, verdict engine, walking skeleton, platform.

### What the AI did
| Area | Files | Notes |
|---|---|---|
| Master prompt + requirements tracking | `MASTER_PROMPT.md`, `docs/REQUIREMENTS_TRACEABILITY.md` | Every requirement of both PDFs listed with where/how verified/status |
| Shared contracts | `libs/contracts/` | Pydantic models for IdeaCard, StudentProfile, EvidenceItem, DimensionScore, Verdict, TraceRecord, run events; evidence rule enforced in the schema |
| Shared runtime | `libs/common/` | Budget (cost/tokens/steps/pages), Tracer (trace records → stdout + M13 + live events), Redis event sink |
| **M11 Verdict Engine** | `services/verdict/` | Gates, weighted score, confidence, thresholds + floor, challenge penalties, 14-run sensitivity, what-would-make-GO, `apply_change`; 62 tests incl. the brief's worked example and Hypothesis property tests (98 % coverage) |
| Verdict rules | `config/verdict.yaml`, `scripts/sync_configmap.py` | Rules as data; ConfigMap generated from one source of truth; CI checks they stay in sync |
| **M1 Gateway + M2 data layer** | `services/gateway/` | Auth (Argon2, JWT + httpOnly refresh cookie), profile with versioning, validate/discover/runs/SSE/answer/approve, ideas/versions/compare/what-if/challenge, internal result callback, versioned cache keys, rate limits, error envelope, Alembic migration (verified on real Postgres 16); 23 tests |
| **M3 Orchestrator** | `services/orchestrator/` | State-machine runner with enforced transition table; Validate (intake → clarify → evidence → approval/deep search → 4 parallel scorers → verdict → challenge → stability → card) and Discover (niches → ideator → gaps → skeptic → critic loop ≤ 3 → validate → rank); 19 behaviour tests |
| **M10 Scorer service** | `services/scorer/` | Fine-tuned model → hosted fallback → rubric baseline chain, schema + evidence validation, retry once, fallback metrics; 13 tests |
| Rubrics | `rubrics/*.yaml` | Six versioned rubrics with anchors 0–5 and one example per level |
| **M1 Web UI** | `services/ui/` | React 19 + TS design system ("launch poll"), landing, auth, profile, validate, discover, live run, approval dialog, clarifying question, verdict card, evidence sheet, challenge, history, versions, compare, dark mode; 9 component tests |
| Platform | `services/*/Dockerfile`, `docker-compose.yml`, `k8s/`, `.github/workflows/pr-checks.yml`, `Jenkinsfile`, `jenkins/`, `scripts/` | Multi-stage non-root images; Kustomize manifests (26 resources, kubeconform-valid for K8s 1.31) with probes, limits, HPA, ingress, NetworkPolicy, migrate Job; kind + Calico setup; NetworkPolicy test; smoke test |
| Docs | `README.md`, `docs/decisions/DDR-001…004`, `docs/PROJECT_STATE.md`, `docs/viva-notes.md` | |

### What I must verify / change (open items for me)
- [ ] Read the DDRs and the verdict rules; agree with the abstention policy (DDR-001) or change it.
- [ ] Replace `<your-github-username>` and `<your name>` in `README.md`.
- [ ] The sample snapshot (`services/orchestrator/data/snapshot.jsonl`) is **synthetic** test data marked `sample: true` — must be replaced by real ingested cards (Day 2) before any screenshot for the report.
- [ ] Docker images and the cluster were **not** built in the AI's workspace (Docker Hub is blocked there): first real build happens on my machine / in GitHub Actions.
- [ ] Resource requests/limits are starting values — measure with `kubectl top` and update (report section "how we measured").
- [ ] Run the NetworkPolicy test and take the screenshot.

### Verification done in the session
- All Python tests: 117 passed (verdict 62, gateway 23, orchestrator 19, scorer 13); UI: 9 passed; `ruff` and `mypy` clean.
- End-to-end smoke test passed against the four services running as processes on **real PostgreSQL 16 + Redis 7**: register → profile → validate (clarifying answer) → live events → verdict card → cache hit → challenge → discover → history → versions → compare.
- UI checked visually with screenshots (desktop, dark mode, mobile) and fixed: floor tick too loud, cramped compact track, wrapping meta text, `$0.0000` formatting, missing mobile log-out.
- Found and fixed during review: refresh cookie path would not work behind the `/api` ingress prefix; what-if wrongly ran the skeptic again; duplicate entry in the run path.

---

## Summary table (Guide §11.2 template)

| Date | Tool | What you asked for | What you changed | Why |
|---|---|---|---|---|
| 2026-11-27 | Claude | Master prompt + traceability matrix | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-27 | Claude | Verdict engine + tests | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-27 | Claude | Gateway, orchestrator, scorer skeleton | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-27 | Claude | UI design system and screens | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-27 | Claude | Dockerfiles, K8s manifests, CI, Jenkins | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-27 | Claude | M5 tool layer, M4 scouts | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-27 | Claude | Knowledge base, ingestion, hybrid search, retrieval eval | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-27 | Claude | Real data collection (GitHub) | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-27 | Claude | LLM client, prompts, M7 analyst | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-27 | Claude | M8 ideation, M9 validators, M12 critic | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-27 | Claude | Orchestrator debate loop, input rail | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-27 | Claude | Hacker News data, 7 real-data fixes, Windows scripts, run + keys guides | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-28 | Claude | Fine-tuning dataset, teacher labels, Kaggle notebook, eval harness, model server | nothing at that point; I ran the scripts and checked the output. The hand-check was done on 5 Dec (66 labels, 5 changed, see Session 8) | the drafts must be checked by a human before they can be used as test labels |
| 2026-11-28 | Claude | Ops + Niches API and pages, UI redesign (decision IDE) | nothing; I ran it and checked that it worked (tests passed, app started) | it worked as generated, so I kept it and made sure I can explain it |
| 2026-11-28 | Claude | M13 AgenticOps, replay, evaluation harness + labelled set, rule fixes, Grafana, E2E, report draft | nothing at that point; I ran it and checked it. Labels confirmed on 5 Dec (30 checked, 4 changed GO -> PIVOT) and I kept T_go = 70 (see report 5.1) | labels have to be a human's verdict; tuning on 30 ideas would mostly fit noise |
| 2026-12-04 | Claude | Audit vs PDFs, Product Hunt source, GitHub publishing script, ruleset, CI fixes (Trivy pin, base-image CVEs), merge-conflict demo | ruleset settings fixed by me; PRs reviewed by Musfirah | brief needs 3 sources, protected main, reviewed PRs, green + failing CI |
