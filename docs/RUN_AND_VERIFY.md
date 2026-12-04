# Run and verify on Windows (VS Code)

Everything below is typed in the **VS Code terminal** (Terminal → New Terminal, PowerShell) with the folder
`E:\SCD_P\idea-validator` open. Each step says what you should see. If you see something else, the step tells you
what it usually means.

You need once: **Python 3.12**, **Node 20+**, **Docker Desktop** (running), **Git**.
Check: `py -3.12 --version` → `Python 3.12.x` · `node --version` → `v20` or newer · `docker version` → shows *Server* ·
`git --version`.

> If PowerShell says *running scripts is disabled on this system*, run once:
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` and answer `Y`.

---

## 1. Set up (once, about 5 minutes)

```powershell
.\scripts\dev_setup.ps1
```

You should see `Python packages installed`, `UI packages installed`, `.env created with random dev secrets` and
`Done`. Then pick the interpreter in VS Code: **Ctrl+Shift+P → Python: Select Interpreter → `.venv`**.

## 2. Run every test (what CI runs) — about 4 minutes

```powershell
.\scripts\test_all.ps1
```

Expected, in order (numbers can only go up as work is added):

| Block | You should see |
|---|---|
| lint + types | `All checks passed!` and `Success: no issues found in 29 source files` |
| services/verdict | `62 passed` |
| services/gateway | `24 passed` |
| services/orchestrator | `21 passed` |
| services/scorer | `13 passed` |
| services/tools | `23 passed` |
| services/scouts | `7 passed` |
| services/kb | `6 passed` |
| services/analyst | `8 passed` |
| services/ideation | `10 passed` |
| services/validators | `7 passed` |
| services/critic | `11 passed` |
| libs/kbcore | `12 passed` |
| libs/common | `8 passed` |
| retrieval gate | `3 passed` (takes 2–3 minutes: it loads 7,305 real records into a fresh database) |
| UI | `Tests 9 passed (9)` and no TypeScript errors |
| end | **`ALL CHECKS PASSED`** in green |

Faster run while you work: `.\scripts\test_all.ps1 -SkipGate -SkipUI`.
One service only: `cd services\verdict; ..\..\.venv\Scripts\python -m pytest -q; cd ..\..`

Usual problems: `docker: error during connect` → start Docker Desktop. A few tests in `kb`/`analyst`/`kbcore`
show `s` (skipped) → the test database did not start; run the script again.

## 3. Run the whole app (Docker) — first build 10–15 minutes

```powershell
.\scripts\up.ps1
```

You should see all containers *Started*, then the import result:

```json
{ "seen": 7305, "added": ..., "merged": 23, ... }
```

then the analyst result (`"cards": 5275`, about 29 niches, about 110 gaps) and a `docker compose ps` table where
every service is `running` / `healthy`.

Open **http://localhost:8080**:

1. **Register** with any email and a password of 8+ characters → you land on your profile.
2. **Profile**: skills `python, react`, interests `edtech`, 10 hours/week, 12 weeks → *Save*.
3. **Validate**: paste *"A study planner for university students that reads the course outline and builds a weekly
   revision schedule with reminders"* → *Validate*. You see agents working live (retriever, scorers, verdict engine,
   critic) with a spend counter, then the **verdict card**: a decision (on the current data it is **PIVOT ≈ 67/100**),
   six scores with evidence links, the gates, the weights and a stability line (14 sensitivity runs).
4. **What-if**: change one fact (e.g. hours) → a version 2 appears and only the affected dimensions are re-scored.
5. **Challenge** a score → the critic checks the claim against the evidence; an unsupported claim is removed and the
   score is recomputed.
6. **Discover**: niche `edtech`, 3 ideas → niches *Students, study…*, *Flashcards, anki…*, *Language learning…*,
   then three ranked ideas, each with its own verdict.
7. **History / Compare**: both ideas listed, versions listed, side-by-side on six dimensions.

API docs: **http://localhost:8000/docs**. Metrics: **http://localhost:8000/metrics**.

Automatic check of all of the above:

```powershell
.\.venv\Scripts\python scripts\smoke_test.py --api http://localhost:8000
```

Expected: 18 lines with ✔ and **`SMOKE TEST PASSED`**.

Stop everything: `docker compose down` (add `-v` to also delete the database).

> Honest note: the Docker images were written and the code inside them is tested, but the images themselves were
> first built on your PC — the AI's workspace had no Docker Hub access. If a build fails, copy the error into the
> chat; that is expected on a first build and quick to fix.

## 4. Check the LLM key (after you add it to `.env`)

```powershell
.\.venv\Scripts\python scripts\check_llm.py
```

Expected: `✔ LLM ok: model=<your model>  reply={"ok": true, ...}  tokens in/out=…  latency=…s`.
Which model ids your key can use: `.\.venv\Scripts\python scripts\check_llm.py --list`.
`401` → wrong key · `404` / `model_not_found` → wrong model name · `429` → free-tier rate limit, wait a minute.
After that, restart the agents so they read it: `docker compose up -d analyst ideation validators critic`.
In the UI the trace now shows model calls with tokens and cost instead of `baseline`.

## 5. Collect more real data (Reddit / Product Hunt / more HN)

```powershell
.\.venv\Scripts\python scripts\collect_snapshot.py --sources reddit --limit 800
docker compose run --rm ingestion import /data/snapshot/raw.jsonl.gz
docker compose exec analyst python -m src.main analyze
```

Expected from the collector: a JSON summary with `"reddit": 800` (or fewer), the number of requests, and
`injections_removed` (usually 0–3). Without keys you get a clear error from the tool layer (`credentials missing for oauth.reddit.com: set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET in .env`),
and **nothing is scraped** — Reddit's robots.txt forbids it, so only the official API is used.
Then re-run step 2 (`test_all.ps1`); if the retrieval gate fails only because the numbers changed with the new data,
update the baseline with `python eval/retrieval/run_eval.py` and copy the new summary into
`eval/retrieval/baseline.json` (explain the change in the PR).

## 6. Native run without Docker (optional, Git Bash / WSL)

`./scripts/run_local.sh start` starts all 11 back-end services on ports 8100–8110 with the light CI models;
`python scripts/smoke_test.py --api http://127.0.0.1:8100` must print `SMOKE TEST PASSED`; `./scripts/run_local.sh stop`.
Needs Postgres+pgvector on 5432 and Redis on 6379.


## 7. Day 4 — verify the fine-tuning pipeline, the model server and the new UI

**New UI packages first** (motion, JetBrains Mono, IBM Plex Sans):
```powershell
cd services\ui; npm install; npm test; npm run build; cd ..\..
```
Expected: `Tests  13 passed (13)` and `✓ built in …s`.

**Fine-tuning data rules** (also part of `test_all.ps1` now):
```powershell
cd jobs\finetune; python -m pytest -q
```
Expected: `12 passed`. Then look at the data yourself: `type data\dataset_card.json` → 324 examples, splits 222 / 36 / 66,
`score_levels_present` 0.0 … 5.0, `hand_checked_in_test: 0` until you review.

**Your hand check** (the test set's gold labels — do it yourself, ~20 minutes):
```powershell
python -m finetune.review          # Enter = accept · 2.5 = new score · a = abstain · q = stop (resumes later)
python -m finetune.review --summary
python -m finetune.prepare         # now succeeds: hand_checked_in_test ≥ 60
```

**Kaggle + comparison table:** follow `jobs/finetune/README.md` §3–4. Expected at the end: `eval/results/finetune/comparison.md`
with five rows (rubric baseline, base, fine-tuned, hosted, teacher).

**Model server** (after you have `models\scorer-q4_k_m.gguf`):
```powershell
docker compose --profile model up -d --build model-server
curl.exe http://localhost:8081/health                      # {"status":"ok"}
cd jobs\finetune; python -m finetune.evaluate model --url http://localhost:8081
```
Then set `SCORER_MODE=model` and `MODEL_URL=http://model-server:8080` in `.env`, `docker compose up -d scorer`, validate an
idea, and open **Ops**: "Who produced each score" shows *fine-tuned model*. Stop the model server and validate again: the
scores move to *hosted fallback* / *rubric baseline* and "scorer fallbacks" goes up — the fallback chain working.

**New pages:** `docker compose up -d --build ui gateway` → http://localhost:8080
- every page is a tab (`validate.idea`, `discover.run`, `niches.map`, `history.log`, `ops.metrics`, `profile.yaml`); Ctrl+K opens the command palette;
- **Niches**: needs the analyst map once — `docker compose exec analyst python -m src.main analyze`; click a niche → launches chart + gaps;
- **Ops**: tiles, runs-per-day chart, verdicts, scoring backends, latency table (refreshes every 30 s);
- theme button (sun/moon) in the top right switches dark ↔ light.

**Kubernetes:** `kustomize build k8s/overlays/local-model | kubeconform -strict -summary` → `Valid: 50`.
