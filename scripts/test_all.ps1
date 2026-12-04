# Runs everything CI runs (Windows PowerShell, from the repo root):   .\scripts\test_all.ps1  [-SkipGate] [-SkipUI]
# Starts a throw-away pgvector database in Docker on port 5433 for the KB tests (removed at the end).
param([switch]$SkipGate, [switch]$SkipUI)
$ErrorActionPreference = "Continue"   # native tools write warnings to stderr; exit codes are checked instead
Set-Location (Split-Path $PSScriptRoot -Parent)
$failed = @()

if (-not (Test-Path ".\.venv\Scripts\python.exe")) { Write-Host "Run .\scripts\dev_setup.ps1 first" -ForegroundColor Red; exit 1 }
docker info *> $null
if ($LASTEXITCODE) { Write-Host "Docker Desktop is not running - start it and try again" -ForegroundColor Red; exit 1 }
docker rm -f iv-test-pg *> $null
docker run -d --name iv-test-pg -e POSTGRES_USER=app -e POSTGRES_PASSWORD=app -e POSTGRES_DB=kb_test -p 5433:5432 pgvector/pgvector:pg16 | Out-Null
# the image restarts Postgres once after its first init, so wait for "ready" twice
foreach ($round in 1, 2) {
  for ($i = 0; $i -lt 60; $i++) { docker exec iv-test-pg pg_isready -h 127.0.0.1 -U app *> $null; if ($LASTEXITCODE -eq 0) { break }; Start-Sleep 1 }
  Start-Sleep 3
}
$py = (Resolve-Path ".\.venv\Scripts\python.exe").Path
$env:TEST_KB_DSN = "postgresql://app:app@127.0.0.1:5433/kb_test"

Write-Host "`n== lint + types" -ForegroundColor Cyan
& $py -m ruff check . ; if ($LASTEXITCODE) { $failed += "ruff" }
& $py -m mypy libs/contracts/contracts services/verdict/src libs/kbcore/kbcore services/tools/src libs/common/common jobs/finetune/finetune jobs/evaluation/evaluation
if ($LASTEXITCODE) { $failed += "mypy" }

foreach ($s in "verdict","gateway","orchestrator","scorer","tools","scouts","kb","analyst","ideation","validators","critic","agentops") {
  Write-Host "`n== services/$s" -ForegroundColor Cyan
  Push-Location "services\$s"; & $py -m pytest -q -p no:cacheprovider; if ($LASTEXITCODE) { $failed += $s }; Pop-Location
}
foreach ($l in "kbcore","common") {
  Write-Host "`n== libs/$l" -ForegroundColor Cyan
  Push-Location "libs\$l"; & $py -m pytest -q -p no:cacheprovider; if ($LASTEXITCODE) { $failed += $l }; Pop-Location
}
Write-Host "`n== jobs/finetune (dataset rules)" -ForegroundColor Cyan
Push-Location "jobs\finetune"; & $py -m pytest -q -p no:cacheprovider; if ($LASTEXITCODE) { $failed += "finetune" }; Pop-Location
Write-Host "`n== jobs/evaluation (harness)" -ForegroundColor Cyan
Push-Location "jobs\evaluation"; & $py -m pytest -q -p no:cacheprovider; if ($LASTEXITCODE) { $failed += "evaluation" }; Pop-Location
if (-not $SkipGate) {
  Write-Host "`n== retrieval quality gate (about 2-3 minutes)" -ForegroundColor Cyan
  & $py -m pytest -q eval/retrieval; if ($LASTEXITCODE) { $failed += "retrieval-gate" }
}
if (-not $SkipUI) {
  Write-Host "`n== UI" -ForegroundColor Cyan
  Push-Location services\ui; npm test; if ($LASTEXITCODE) { $failed += "ui" }; npm run typecheck; if ($LASTEXITCODE) { $failed += "ui-types" }; Pop-Location
}
docker rm -f iv-test-pg *> $null
if ($failed.Count) { Write-Host "`nFAILED: $($failed -join ', ')" -ForegroundColor Red; exit 1 }
Write-Host "`nALL CHECKS PASSED" -ForegroundColor Green
