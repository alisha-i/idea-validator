# One-time setup on Windows (PowerShell, from the repo root):   .\scripts\dev_setup.ps1
# Needs: Python 3.12, Node 20+, Docker Desktop. Creates .venv, installs every service's packages, the UI packages,
# and a local .env with random dev secrets (never committed - .env is in .gitignore).
$ErrorActionPreference = "Continue"   # pip / npm print warnings on stderr; exit codes are checked instead
function Stop-If($what) { if ($LASTEXITCODE) { Write-Host "FAILED: $what (see the lines above)" -ForegroundColor Red; exit 1 } }
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Test-Path .venv)) {
  # Python 3.12 (what CI uses), else 3.13; newer versions lack wheels for some pinned packages
  if (Get-Command py -ErrorAction SilentlyContinue) {
    py -3.12 -m venv .venv *> $null
    if ($LASTEXITCODE) { py -3.13 -m venv .venv }
  } else { python -m venv .venv }
  Stop-If "creating .venv (install Python 3.12 from python.org, then run this again)"
}
$py = ".\.venv\Scripts\python.exe"
Write-Host "[1/3] Installing Python packages - takes 3-5 minutes, the screen stays quiet; do not press Ctrl+C" -ForegroundColor Cyan
& $py -m pip install --upgrade pip -q
& $py -m pip install -q -r requirements-dev.txt; Stop-If "pip install requirements-dev.txt"
Get-ChildItem services\*\requirements.txt | ForEach-Object {
  Write-Host "      $($_.Directory.Name)"
  & $py -m pip install -q -r $_.FullName; Stop-If "pip install $($_.FullName)"
}
Write-Host "Python packages installed" -ForegroundColor Green

Write-Host "[2/3] Installing UI packages (npm) - 1-2 minutes" -ForegroundColor Cyan
Push-Location services\ui; npm ci --no-audit --no-fund; $npmCode = $LASTEXITCODE; Pop-Location
if ($npmCode) { Write-Host "FAILED: npm ci (is Node 20+ installed? node --version)" -ForegroundColor Red; exit 1 }
Write-Host "UI packages installed" -ForegroundColor Green

Write-Host "[3/3] Creating .env" -ForegroundColor Cyan
if (-not (Test-Path .env)) {
  function New-Secret { -join ((48..57) + (97..122) | Get-Random -Count 32 | ForEach-Object { [char]$_ }) }
  (Get-Content .env.example) `
    -replace '^POSTGRES_PASSWORD=$', "POSTGRES_PASSWORD=$(New-Secret)" `
    -replace '^JWT_SECRET=$', "JWT_SECRET=$(New-Secret)" `
    -replace '^INTERNAL_TOKEN=$', "INTERNAL_TOKEN=$(New-Secret)" | Set-Content .env
  Write-Host ".env created with random dev secrets - add your LLM / Reddit keys there" -ForegroundColor Green
} else { Write-Host ".env already exists - kept as it is" -ForegroundColor Green }
Write-Host "Done. Next: .\scripts\test_all.ps1" -ForegroundColor Cyan
