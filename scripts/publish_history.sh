#!/usr/bin/env bash
# Puts the project on GitHub as small, honest conventional commits — run it on YOUR machine (your git name/email).
#
#   bash scripts/publish_history.sh init <github-url>   # 1) git init, first commit on main, push main
#        → then on GitHub: Settings → Branches → protect main (require 1 approving review + "PR checks")
#   bash scripts/publish_history.sh days1-3              # 2) feature branch with Days 1–3 as module commits, push
#        → open ONE pull request, request Musfirah's review, she approves, you merge
#
# Commits group the code by module (what it is), not by fake dates. Re-running skips anything already committed.
set -euo pipefail
cd "$(dirname "$0")/.."

c() {  # c "message" paths...  — commits only if those paths have changes
  git add -- "${@:2}" 2>/dev/null || true
  if git diff --cached --quiet; then echo "· skip (nothing new): $1"; else git commit -q -m "$1" && echo "✔ $1"; fi
}

case "${1:-}" in
init)
  url="${2:?usage: publish_history.sh init https://github.com/<you>/idea-validator.git}"
  [ -d .git ] || git init -q -b main
  git config core.autocrlf false
  c "chore: repository layout, tooling, line endings and master prompt" \
    .gitignore .gitattributes .dockerignore pyproject.toml requirements-dev.txt .env.example MASTER_PROMPT.md CLAUDE.md AGENTS.md
  c "docs: project README" README.md
  git remote get-url origin >/dev/null 2>&1 || git remote add origin "$url"
  git push -u origin main
  echo; echo "Next: protect main on GitHub, then run: bash scripts/publish_history.sh days1-3"
  ;;
days1-3)
  git switch -c feat/days-1-3-platform-data-agents 2>/dev/null || git switch feat/days-1-3-platform-data-agents
  c "feat(contracts): shared pydantic data contracts" libs/contracts
  c "feat(common): tracing, run events, budgets, LLM client with record/replay, input rail patterns" libs/common prompts
  c "feat(verdict): deterministic verdict engine — gates, weighted score, sensitivity, what-if" services/verdict config/verdict.yaml rubrics
  c "feat(scorer): scoring service with model, hosted and heuristic baseline" services/scorer
  c "feat(tools): M5 tool layer — allow-list, robots.txt, rate limits, cache, sanitiser" services/tools config/tools.yaml
  c "feat(kbcore): KB schema, normalisers, cross-platform merge, hybrid search, snapshot" libs/kbcore config/niches.yaml
  c "feat(kb): knowledge base service with cached hybrid search" services/kb
  c "feat(ingestion): M6i ingestion job (pending + snapshot import/export)" jobs
  c "feat(scouts): HN, GitHub, Reddit and Product Hunt connectors via M5" services/scouts config/scouts.yaml
  c "feat(analyst): M7 niches, monthly trends, rising/saturated status, evidence-backed gaps" services/analyst
  c "feat(ideation): M8 ideator, gap analyst and skeptic with evidence rules" services/ideation
  c "feat(validators): M9 four parallel scorers and effort estimate" services/validators
  c "feat(critic): M12 claim check, input rail and approval rule" services/critic
  c "feat(orchestrator): validate and discover state machines with debate, approvals, re-runs" services/orchestrator
  c "feat(gateway): auth, profiles, runs, SSE, cache, input rail, migrations" services/gateway
  c "feat(ui): launch-poll design system and all main screens" services/ui
  c "feat(data): real snapshot — 7,305 records from GitHub and Hacker News via M5" data scripts/collect_snapshot.py
  c "test(eval): 24 hand-written retrieval queries and CI quality gate" eval
  c "ci: pull-request checks and Jenkins delivery pipeline" .github Jenkinsfile jenkins
  c "feat(k8s): kustomize manifests, network policies, CronJobs, cluster scripts, compose" k8s docker-compose.yml scripts Makefile
  c "docs: decisions, AI-usage log, traceability, run guide, viva notes" docs
  c "chore: remaining files" .
  git push -u origin feat/days-1-3-platform-data-agents
  echo; echo "Now open the pull request on GitHub and request Musfirah's review."
  ;;
*) sed -n '2,10p' "$0"; exit 2 ;;
esac
