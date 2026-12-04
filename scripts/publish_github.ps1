# Publish the project to GitHub as many small, honest conventional commits (grouped by module, real content).
#   powershell -ExecutionPolicy Bypass -File .\scripts\publish_github.ps1 init    -> first commits on main + push
#   (then protect main on GitHub)
#   powershell -ExecutionPolicy Bypass -File .\scripts\publish_github.ps1 stack   -> 8 stacked feature branches, pushed
# Re-running is safe: anything already committed is skipped.
param([Parameter(Mandatory = $true)][ValidateSet("init", "stack")][string]$Step,
      [string]$Url = "https://github.com/alisha-i/idea-validator.git")
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$script:pushed = @()

function Fail([string]$m) { Write-Host $m -ForegroundColor Red; exit 1 }

# C "message" path1 path2 ... ":(exclude)path"  -> commits only if those paths changed
function C([string]$msg, [string[]]$paths) {
  $inc = @($paths | Where-Object { -not $_.StartsWith(":") -and (Test-Path $_) })
  $exc = @($paths | Where-Object { $_.StartsWith(":") })
  if ($inc.Count -eq 0) { Write-Host "  skip (missing): $msg" -ForegroundColor DarkGray; return }
  git add -A -- ($inc + $exc) 2>$null
  git diff --cached --quiet
  if ($LASTEXITCODE -eq 0) { Write-Host "  skip (nothing new): $msg" -ForegroundColor DarkGray; return }
  git commit -q -m $msg
  if ($LASTEXITCODE) { Fail "commit failed: $msg" }
  Write-Host "  + $msg" -ForegroundColor Green
}

# one feature commit (code, Dockerfile, requirements) + one test commit per module
function Mod([string]$dir, [string]$scope, [string]$what, [string]$tests = "unit and behaviour tests") {
  C "feat(${scope}): $what" @($dir, ":(exclude)$dir/tests")
  C "test(${scope}): $tests" @("$dir/tests")
}

function Branch([string]$name) {
  git switch -c $name 2>$null
  if ($LASTEXITCODE) { git switch $name 2>$null; if ($LASTEXITCODE) { Fail "cannot switch to $name" } }
  Write-Host "`n== $name" -ForegroundColor Cyan
}

function Push([string]$name) {
  git push -u origin $name
  if ($LASTEXITCODE) { Fail "push failed: $name" }
  $script:pushed += $name
}

if (-not (git config user.email)) {
  Fail "Set your git name/email first:  git config --global user.name ""Alisha Iqbal""  and  git config --global user.email ""<your github email>"""
}

if ($Step -eq "init") {
  if (-not (Test-Path .git)) { git init -q -b main }
  git config core.autocrlf false
  C "chore: git ignore rules and line-ending attributes" @(".gitignore", ".gitattributes", ".dockerignore")
  C "chore: python tooling (ruff, mypy, pytest) and dev requirements" @("pyproject.toml", "requirements-dev.txt")
  C "chore: environment template with variable names only" @(".env.example")
  C "docs: master build prompt and AI agent instructions" @("MASTER_PROMPT.md", "CLAUDE.md", "AGENTS.md")
  C "docs: project README with run commands" @("README.md")
  git remote get-url origin *> $null
  if ($LASTEXITCODE) { git remote add origin $Url }
  git ls-remote --exit-code --heads origin main *> $null
  if ($LASTEXITCODE -eq 0) { git pull --no-rebase --no-edit --allow-unrelated-histories -X ours origin main }
  Push "main"
  Write-Host "`nDONE. Now protect main on GitHub, then run:  .\scripts\publish_github.ps1 stack" -ForegroundColor Yellow
  exit 0
}

# ---------------- stack: each branch starts from the previous one ----------------
if (-not (Test-Path .git)) { Fail "Run the init step first." }
git switch main 2>$null

Branch "feat/contracts-common"
C "feat(contracts): shared Pydantic contracts - IdeaCard, StudentProfile, Evidence, DimensionScore, Verdict, TraceRecord" @("libs/contracts")
C "feat(common): config, JSON logging, trace client, budgets, run events" @("libs/common", ":(exclude)libs/common/tests", ":(exclude)libs/common/common/llm.py")
C "feat(common): LLM client with cost tracking, fallback and record/replay" @("libs/common/common/llm.py")
C "test(common): LLM client, budgets, input-rail and evidence tests" @("libs/common/tests")
C "feat(prompts): versioned prompt registry for every agent" @("prompts")
Push "feat/contracts-common"

Branch "feat/verdict-engine"
C "feat(config): verdict weights presets, thresholds, floor and sensitivity settings" @("config/verdict.yaml")
C "feat(rubrics): versioned rubric per dimension with anchors 0-5 and examples" @("rubrics")
Mod "services/verdict" "verdict" "deterministic M11 engine - gates, weighted score, confidence, sensitivity, what-if" "gates, threshold edges, sensitivity, what-if, golden worked example, property tests"
Mod "services/scorer" "scorer" "M10 scoring service - model first, retry once, hosted fallback, heuristic baseline" "schema validation, retry and fallback tests"
Push "feat/verdict-engine"

Branch "feat/data-kb"
C "feat(config): tool-layer allow-list, rate limits and source credentials" @("config/tools.yaml")
Mod "services/tools" "tools" "M5 tool layer - allow-list, robots.txt, rate limits, cache, sanitiser" "allow-list, robots, rate limit and poisoned-page tests"
C "feat(config): niche seeds and scout source settings" @("config/niches.yaml", "config/scouts.yaml")
Mod "libs/kbcore" "kbcore" "KB schema, normalisers, cross-platform merge, hybrid search and rerank" "pgvector search, dedupe and idempotent ingestion tests"
Mod "services/kb" "kb" "M6 knowledge base service with filters, freshness and cached hybrid search"
C "feat(ingestion): M6i ingestion job - normalise, dedupe, chunk, embed, index, snapshot import/export" @("jobs/ingestion")
Mod "services/scouts" "scouts" "M4 Hacker News, GitHub, Reddit and Product Hunt connectors via M5" "source failure and empty-source tests"
C "feat(data): snapshot collector running the real M5 controls" @("scripts/collect_snapshot.py")
C "feat(data): real snapshot - GitHub, Hacker News and Product Hunt records" @("data")
C "test(eval): 24 hand-written retrieval queries, labels and CI quality gate" @("eval/retrieval")
Push "feat/data-kb"

Branch "feat/agents"
Mod "services/analyst" "analyst" "M7 niches, monthly trends, rising/flat/saturated status and gap list"
Mod "services/ideation" "ideation" "M8 ideator, gap analyst and skeptic with evidence rules"
Mod "services/validators" "validators" "M9 four parallel scorers with rubric features and effort estimate"
Mod "services/critic" "critic" "M12 claim check, injection defence, input rail and approval rule"
Mod "services/orchestrator" "orchestrator" "M3 validate and discover state machines - debate, budgets, approvals, re-runs" "debate cap, budget approval, invalid JSON and timeout behaviour tests"
Push "feat/agents"

Branch "feat/gateway-ui"
Mod "services/gateway" "gateway" "M1/M2 API gateway - auth, profiles, runs, SSE, cache, rate limits, migrations" "API, auth, cache-key and input-rail tests"
C "feat(ui): design system, app shell and config (runtime API URL via env.js)" @("services/ui", ":(exclude)services/ui/src", ":(exclude)services/ui/tests", ":(exclude)services/ui/e2e")
C "feat(ui): screens - profile, discover, live run, verdict card, what-if, challenge, history, compare, ops" @("services/ui/src")
C "test(ui): component tests for verdict card, gates, dimensions, approval modal, timeline, profile form" @("services/ui/tests")
C "test(ui): Playwright end-to-end smoke test" @("services/ui/e2e")
Push "feat/gateway-ui"

Branch "feat/finetune-agentops"
Mod "jobs/finetune" "finetune" "M10t dataset builder, teacher labels, review CLI, Kaggle QLoRA notebook, evaluation" "split-by-idea, JSONL format and evaluation tests"
C "feat(model-server): llama.cpp container for the fine-tuned GGUF scorer" @("services/model-server", "models")
Mod "services/agentops" "agentops" "M13 trace store, run index, prompt/rubric registry, metrics" "trace, registry, metrics and replay tests"
C "feat(agentops): replay command for stored runs" @("scripts/replay.py", "scripts/replay.sh")
Mod "jobs/evaluation" "evaluation" "evaluation harness - agreement, confusion matrix, false GO, drift report"
C "test(eval): labelled ideas set for verdict tuning (never used for training)" @("eval/labelled")
C "test(eval): evaluation results, tuning table and nightly baseline" @("eval/results", "eval/baseline_eval.json")
Push "feat/finetune-agentops"

Branch "ci/platform"
C "ci: GitHub Actions PR checks - lint, types, tests, retrieval gate, docker build, Trivy, kubeconform, secret scan" @(".github")
C "ci(jenkins): Jenkinsfile - build, SHA tag, push, deploy, smoke, nightly evaluation" @("Jenkinsfile")
C "ci(jenkins): Jenkins in Docker with Docker and kubectl access" @("jenkins")
C "feat(k8s): kustomize base - deployments, services, probes, limits, HPA, ingress" @("k8s/base")
C "feat(k8s): network policies, model-server and monitoring components" @("k8s/components")
C "feat(k8s): local overlays" @("k8s/overlays")
C "feat(k8s): CronJobs and Jobs - scouts, ingestion, analyst, evaluation, migrations" @("k8s/jobs")
C "feat(k8s): kind + Calico cluster config" @("k8s/cluster")
C "feat(compose): docker-compose for local development and monitoring" @("docker-compose.yml", "k8s/compose")
C "chore(scripts): cluster, build, deploy, smoke, netpol and eval scripts" @("scripts", "Makefile")
Push "ci/platform"

Branch "docs/report-decisions"
C "docs(ddr): design decision records" @("docs/decisions")
C "docs: requirements traceability, project state and run/verify guides" @("docs/REQUIREMENTS_TRACEABILITY.md", "docs/PROJECT_STATE.md", "docs/RUN_AND_VERIFY.md", "docs/SETUP_KEYS_AND_GITHUB.md")
C "docs: AI-usage log and viva notes" @("docs/ai-usage-log.md", "docs/viva-notes.md")
C "docs(report): report draft" @("docs/report")
C "docs: UI screenshots" @("docs/screenshots")
C "chore: remaining files" @(".")
Push "docs/report-decisions"

Write-Host "`nALL PUSHED. Open these pull requests IN THIS ORDER (base: main), merge each with 'Create a merge commit':" -ForegroundColor Yellow
$i = 1
foreach ($b in $script:pushed) { Write-Host ("  {0}. https://github.com/alisha-i/idea-validator/compare/main...{1}?expand=1" -f $i, $b); $i++ }
$n = git rev-list --count HEAD
Write-Host "`nTotal commits: $n" -ForegroundColor Green
