# Keys, third data source and GitHub — step by step

Rule for every key below: it goes **only** into `.env` on your PC (and later the Kubernetes Secret / Jenkins
credentials). `.env` is in `.gitignore`, and CI runs gitleaks, so a key that slips into a commit fails the PR.
Never paste a key into a chat, a screenshot or the report.

---

## A. LLM key (free) — 5 minutes

Any OpenAI-compatible API works; the client builds the right URL for each provider (tested). Pick **one**:

**Option 1 — OpenRouter (works from Pakistan, no card)**
1. Open **https://openrouter.ai/keys** → sign up with GitHub or e-mail → **Create key** → copy it.
2. `.env`:
   ```
   LLM_BASE_URL=https://openrouter.ai/api
   LLM_MODEL=openrouter/free
   LLM_API_KEY=<paste here>
   ```
   `openrouter/free` routes each call to a free model. Free models are capped at 20 requests a minute and
   50 a day (1,000 a day after a one-time $10 credit purchase), so keep the LLM for demo runs and screenshots;
   when the cap is reached the agents fall back to their deterministic baselines.
   For repeatable demos record once and replay: `LLM_RECORD=record` for one run, then `LLM_RECORD=replay`.

**Option 2 — Ollama on your own PC (no account, no daily limit, slower)**
1. Install from **https://ollama.com/download** → in PowerShell: `ollama pull qwen2.5:3b` (about 2 GB).
2. `.env` (`host.docker.internal` lets the Docker containers reach Ollama on your PC; for `check_llm.py` on the PC
   itself use `http://localhost:11434/v1`):
   ```
   LLM_BASE_URL=http://host.docker.internal:11434/v1
   LLM_MODEL=qwen2.5:3b
   LLM_API_KEY=ollama
   ```

**Tried and not usable for this project (27 Nov 2026):**
- Groq — sign-up refused (`signup_blocked`).
- Google Gemini — "free tier is not available for this project" (needs billing); new AI Studio keys start with
  `AQ.` and only work on the native endpoint, which the client now uses automatically.
- GitHub Models — retired on 30 July 2026; `models.github.ai` now only answers `OK`.

Then, for every option:
4. Check: `.\.venv\Scripts\python scripts\check_llm.py` → `✔ LLM ok: model=… reply={"ok": true …}`.
   `401` wrong key · `404` wrong model id (run `--list`) · `429` free limit reached — wait, the agents fall back to
   their baselines meanwhile.
5. Restart the agents: `docker compose up -d analyst ideation validators critic`.
6. For the report: run one Validate and one Discover in the UI, then open the run's trace — model calls now show
   tokens and cost per call.

## B. Third data source — Product Hunt (free, instant) — 5 minutes

The project needs **≥3 sources**. We have GitHub and Hacker News (7,305 real records). Reddit is no longer
self-service: since **November 2025** every new Reddit API app needs a manual review under Reddit's
*Responsible Builder Policy*, and small projects are often rejected or wait weeks — too slow for 1 Dec.
So the reliable third source is **Product Hunt's official GraphQL API**:

1. Sign in at **https://www.producthunt.com** (Google login is fine).
2. Open **https://api.producthunt.com/v2/oauth/applications** → **Add an application** → name `idea-validator`,
   redirect URI `https://localhost` → *Create*.
3. On the application page click **Create Token** (developer token) → copy it.
4. `.env`: `PRODUCT_HUNT_TOKEN=<paste here>`
5. Collect and load:
   ```powershell
   .\.venv\Scripts\python scripts\collect_snapshot.py --sources producthunt --limit 800
   docker compose run --rm ingestion import /data/snapshot/raw.jsonl.gz
   docker compose exec analyst python -m src.main analyze
   ```
   Expected: `"producthunt": {"ok": true, "records": …}`. Then `stats` shows three platforms:
   `docker compose run --rm ingestion stats`.
6. If the collector prints an error from `api.producthunt.com`, copy the error line into the chat (the connector is
   tested against recorded responses; a first live call can reveal a changed field).

**Reddit (optional, for the report):** still worth *requesting* — it shows you followed the rules:
https://www.reddit.com/prefs/apps → *create app* → type **script**; if it redirects you to the Responsible
Builder Policy, submit the request form and describe the project honestly (read-only, public posts from
r/SideProject, r/startups, r/EdTech, non-commercial university project). If approved, put `REDDIT_CLIENT_ID` and
`REDDIT_CLIENT_SECRET` in `.env` and run the collector with `--sources reddit`. Without keys, the tool layer refuses
with a clear message and never scrapes reddit.com (its robots.txt forbids crawlers). Put the request screenshot in
the report either way.

## C. GitHub repository + pull request with Musfirah

### C1. Create the repository (once)

1. GitHub → **New repository** → name `idea-validator`, **Public** (markers need access; or Private and invite the
   instructor), **do not** add a README/.gitignore (the project has them) → *Create*.
2. Copy the URL, e.g. `https://github.com/<you>/idea-validator.git`.
3. In VS Code's terminal, use **Git Bash** (Terminal → ⌄ → Git Bash) so the `.sh` script runs:
   ```bash
   git config --global user.name  "Your Name"
   git config --global user.email "the-email-on-your-github-account"
   bash scripts/publish_history.sh init https://github.com/<you>/idea-validator.git
   ```
   Expected: `✔ chore: repository layout…`, `✔ docs: project README`, then the push output and
   `Next: protect main on GitHub…`. (If Git asks you to sign in, use the browser window it opens.)

### C2. Protect `main` (once)

GitHub repo → **Settings → Collaborators → Add people → Musfirah** (she accepts the e-mail invite).
Then **Settings → Branches → Add branch protection rule** (or *Rules → Rulesets*) for `main`:
- ✅ Require a pull request before merging → **Required approvals: 1**
- ✅ Require status checks to pass → search and tick **PR checks** jobs (they appear after the first PR runs)
- ✅ Do not allow bypassing the above settings
Screenshot this page for the report.

### C3. Days 1–3 as one pull request

```bash
bash scripts/publish_history.sh days1-3
```
Expected: about 21 lines `✔ feat(...)…`, then the push and
`Now open the pull request on GitHub…`.

On GitHub: yellow banner **Compare & pull request** → title
`Days 1–3: platform core, real data + knowledge base, agents` → description: what's inside + how you tested it
(paste the `test_all.ps1` result and the smoke test result) → **Reviewers: Musfirah** → *Create pull request*.

Wait for **PR checks** (GitHub Actions) — all green. If one is red, open it, copy the failing lines into the chat.

### C4. What Musfirah does (send her this)

1. Open the PR → **Files changed** → read a few files; leave at least one real comment (e.g. a question on
   `services/verdict/src/engine/core.py`).
2. You answer/fix it (a small commit on the same branch: `git commit -am "fix: …" && git push`).
3. She clicks **Review changes → Approve → Submit review**.
4. You click **Squash and merge** or **Create a merge commit** (keep the commit list: use *merge commit*) →
   **Delete branch**.
5. Locally: `git switch main && git pull`.

Every later day: `git switch -c feat/<name>` → work → commits → `git push -u origin feat/<name>` → PR → Musfirah
reviews → merge. The guide also asks for **one intentional merge-conflict PR**: two branches edit the same line of
`README.md`; merge the first, then resolve the conflict in the second PR on GitHub and screenshot it.
