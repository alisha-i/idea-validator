# Local Kubernetes on minikube (Calico CNI enforces NetworkPolicy) - Windows PowerShell, run from the repo root.
#   .\scripts\k8s.ps1 up        cluster + Calico + ingress + metrics-server + namespace + secret   (~4-8 min first time)
#   .\scripts\k8s.ps1 secret    (re)create app-secrets and restart waiting pods
#   .\scripts\k8s.ps1 images    tag the already-built compose images with the commit SHA, load into minikube (~6-12 min)
#   .\scripts\k8s.ps1 deploy    kustomize overlay k8s/overlays/minikube, wait for jobs + rollouts      (~3-6 min)
#   .\scripts\k8s.ps1 pods      all pods (screenshot: "all pods running")
#   .\scripts\k8s.ps1 netpol    NetworkPolicy test: non-M5 pod blocked, M5 (app=tools) reaches the internet
#   .\scripts\k8s.ps1 rollback  bad release of verdict -> stuck rollout (old pods keep serving) -> rollout undo
#   .\scripts\k8s.ps1 top       kubectl top pods (measured usage, used to set requests/limits)
param([Parameter(Mandatory = $true)][ValidateSet("up", "secret", "images", "deploy", "pods", "netpol", "rollback", "top")][string]$Step,
      [string]$Tag = "")
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$P = "idea-validator"; $NS = "idea-validator"; $REG = "localhost:5001"
if (-not $Tag) { $Tag = (git rev-parse --short=7 HEAD).Trim() }
function Fail([string]$m) { Write-Host $m -ForegroundColor Red; exit 1 }
function Say([string]$m) { Write-Host ("[{0:HH:mm:ss}] {1}" -f (Get-Date), $m) -ForegroundColor Cyan }
function Hex([int]$n) { -join ((1..$n) | ForEach-Object { '{0:x}' -f (Get-Random -Maximum 16) }) }
function EnvFile([string]$k) {
  if (-not (Test-Path .env)) { return "" }
  $l = Get-Content .env | Where-Object { $_ -match "^$k=" } | Select-Object -First 1
  if ($l) { return ($l -split "=", 2)[1].Trim().Trim('"') } else { return "" }
}

function New-AppSecret {
  $pw = Hex 32
  $a = @("-n", $NS, "create", "secret", "generic", "app-secrets",
    "--from-literal=POSTGRES_PASSWORD=$pw",
    "--from-literal=DATABASE_URL=postgresql+asyncpg://app:$pw@postgres:5432/app",
    "--from-literal=KB_DATABASE_URL=postgresql://app:$pw@postgres:5432/kb",
    "--from-literal=JWT_SECRET=$(Hex 64)",
    "--from-literal=INTERNAL_TOKEN=$(Hex 48)")
  foreach ($k in "GITHUB_TOKEN", "REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "PRODUCT_HUNT_TOKEN", "HOSTED_API_KEY", "LLM_API_KEY") {
    $v = EnvFile $k
    if ($v) { $a += "--from-literal=$k=$v" }
  }
  & kubectl @a
  if ($LASTEXITCODE) { Fail "creating app-secrets failed" }
  Say "Created app-secrets (random passwords; API keys read from .env, never committed)."
}

switch ($Step) {
"up" {
  Say "Starting minikube profile '$P' (docker driver, Calico CNI, 4 CPU, 6 GB)..."
  minikube status -p $P *> $null
  if ($LASTEXITCODE) { minikube start -p $P --driver=docker --cni=calico --cpus=4 --memory=6144; if ($LASTEXITCODE) { Fail "minikube start failed - copy the error into the chat" } }
  kubectl config use-context $P | Out-Null
  Say "Addons: ingress + metrics-server..."
  minikube -p $P addons enable ingress | Out-Null
  minikube -p $P addons enable metrics-server | Out-Null
  Say "Waiting for Calico..."
  kubectl -n kube-system rollout status ds/calico-node --timeout=300s
  kubectl get ns $NS *> $null; if ($LASTEXITCODE) { kubectl create ns $NS | Out-Null }
  kubectl -n $NS get secret app-secrets *> $null
  if ($LASTEXITCODE) { New-AppSecret }
  kubectl get nodes -o wide
  Say "Cluster ready. Next: .\scripts\k8s.ps1 images"
}
"images" {
  Say "Tag = $Tag. Reusing the images docker compose already built (no rebuild); building only what is missing."
  $svcs = "gateway orchestrator verdict scorer tools scouts kb analyst ideation validators critic agentops ui".Split(" ")
  foreach ($s in $svcs) {
    docker image inspect "idea-validator-$s" *> $null
    if ($LASTEXITCODE -eq 0) { docker tag "idea-validator-$s" "$REG/${s}:$Tag" }
    elseif ($s -eq "ui") { docker build -t "$REG/ui:$Tag" services/ui }
    elseif ($s -eq "kb") { docker build --build-arg WITH_MODELS=0 -f services/kb/Dockerfile -t "$REG/kb:$Tag" . }
    else { docker build -f "services/$s/Dockerfile" -t "$REG/${s}:$Tag" . }
    if ($LASTEXITCODE) { Fail "image $s failed" }
  }
  Say "Building ingestion (with the current 3-source snapshot) and evaluation..."
  docker build --build-arg WITH_MODELS=0 -f jobs/ingestion/Dockerfile -t "$REG/ingestion:$Tag" .; if ($LASTEXITCODE) { Fail "ingestion build failed" }
  docker build -f jobs/evaluation/Dockerfile -t "$REG/evaluation:$Tag" .; if ($LASTEXITCODE) { Fail "evaluation build failed" }
  foreach ($s in ($svcs + "ingestion", "evaluation")) {
    Say "Loading $s into minikube..."
    minikube -p $P image load "$REG/${s}:$Tag"; if ($LASTEXITCODE) { Fail "load $s failed" }
  }
  Say "All images loaded. Next: .\scripts\k8s.ps1 deploy"
}
"deploy" {
  $imgs = ("gateway orchestrator verdict scorer tools scouts kb analyst ideation validators critic agentops ingestion evaluation ui".Split(" ") |
           ForEach-Object { "  - { name: $REG/$_, newTag: `"$Tag`" }" }) -join "`n"
  $k = @"
# minikube overlay (generated by scripts/k8s.ps1 deploy): images tagged with the commit SHA, light embedder for a laptop.
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources: [../local]
images:
$imgs
patches:
  - target: { kind: ConfigMap, name: app-config }
    patch: |-
      - { op: replace, path: /data/EMBEDDER, value: hash }
      - { op: replace, path: /data/RERANKER, value: lexical }
"@
  [IO.File]::WriteAllText((Join-Path (Get-Location) "k8s/overlays/minikube/kustomization.yaml"), $k.Replace("`r`n", "`n"))
  kubectl config use-context $P | Out-Null
  kubectl -n $NS delete job migrate kb-load-snapshot --ignore-not-found | Out-Null
  Say "kubectl apply -k k8s/overlays/minikube"
  kubectl apply -k k8s/overlays/minikube; if ($LASTEXITCODE) { Fail "apply failed" }
  Say "Waiting for migrations..."
  kubectl -n $NS wait --for=condition=complete job/migrate --timeout=240s
  Say "Waiting for the snapshot load into the KB (can take a few minutes)..."
  kubectl -n $NS wait --for=condition=complete job/kb-load-snapshot --timeout=900s
  foreach ($d in "agentops verdict scorer tools kb analyst ideation validators critic scouts orchestrator gateway ui".Split(" ")) {
    kubectl -n $NS rollout status deploy/$d --timeout=240s
  }
  kubectl -n $NS get pods
  Say "Done. Screenshot this pod list. Next: .\scripts\k8s.ps1 netpol"
}
"secret" {
  kubectl -n $NS delete secret app-secrets --ignore-not-found | Out-Null
  New-AppSecret
  Say "Restarting pods that were waiting for the secret..."
  kubectl -n $NS delete pod --field-selector=status.phase=Pending | Out-Null
  Say "Wait ~1-2 min, then: .\scripts\k8s.ps1 pods"
}
"pods" { kubectl -n $NS get pods -o wide; kubectl -n $NS get deploy,sts,cronjob,hpa,netpol }
"netpol" {
  $t = "https://hacker-news.firebaseio.com/v0/maxitem.json"
  function Probe([string]$app) {
    $name = "np-$app-" + (Get-Random -Maximum 9999)
    $o = kubectl -n $NS run $name --rm -i --restart=Never --labels="app=$app" --image=curlimages/curl:8.11.1 --command -- curl -s -m 8 -o /dev/null -w "%{http_code}" $t 2>$null
    return ("" + $o).Trim()
  }
  Say "From a non-M5 pod (app=orchestrator) -> $t"; $a = Probe "orchestrator"; Write-Host "  result: $(if ($a -match '^[23]') { $a } else { 'BLOCKED' })"
  Say "From an M5 pod (app=tools) -> $t";           $b = Probe "tools";        Write-Host "  result: $(if ($b -match '^[23]') { $b } else { 'BLOCKED' })"
  if ($a -match '^[23]') { Fail "FAIL: non-M5 pod reached the internet" }
  if ($b -notmatch '^[23]') { Fail "FAIL: M5 pod could not reach the internet" }
  Write-Host "PASS: only M5 (tools) has internet egress" -ForegroundColor Green
}
"rollback" {
  Say "Current verdict image:"; kubectl -n $NS get deploy verdict -o jsonpath="{.spec.template.spec.containers[0].image}"; Write-Host ""
  Say "Releasing a BAD image (tag that does not exist)..."
  kubectl -n $NS set image deploy/verdict verdict=$REG/verdict:bad-release
  kubectl -n $NS rollout status deploy/verdict --timeout=40s
  Say "Rollout is stuck; maxUnavailable 0 keeps the old pods serving:"; kubectl -n $NS get pods -l app=verdict
  kubectl -n $NS rollout history deploy/verdict
  Say "kubectl rollout undo"
  kubectl -n $NS rollout undo deploy/verdict
  kubectl -n $NS rollout status deploy/verdict --timeout=120s
  kubectl -n $NS get pods -l app=verdict
}
"top" { kubectl -n $NS top pods; kubectl top nodes }
}
