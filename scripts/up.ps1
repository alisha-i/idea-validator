# Whole app in Docker (Windows PowerShell, from the repo root):   .\scripts\up.ps1   then open http://localhost:8080
# Builds the images, starts every service, loads the real snapshot into the KB and runs the niche analyst once.
# First build downloads the embedding models (a few minutes). Light mode without models:  $env:WITH_MODELS="0"; $env:EMBEDDER="hash"; $env:RERANKER="lexical"
$ErrorActionPreference = "Continue"   # docker prints progress on stderr; exit codes are checked instead
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not (Test-Path .env)) { Write-Host "Run .\scripts\dev_setup.ps1 first (creates .env)" -ForegroundColor Red; exit 1 }
docker compose up --build -d
if ($LASTEXITCODE) { Write-Host "docker compose up failed - copy the error above into the chat" -ForegroundColor Red; exit 1 }
docker compose run --rm ingestion import /data/snapshot/raw.jsonl.gz
docker compose exec analyst python -m src.main analyze
docker compose ps
Write-Host "`nUI: http://localhost:8080    API: http://localhost:8000/docs" -ForegroundColor Green
Write-Host "Smoke test:  .\.venv\Scripts\python scripts\smoke_test.py --api http://localhost:8000" -ForegroundColor Cyan
