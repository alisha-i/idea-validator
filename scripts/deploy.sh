#!/usr/bin/env bash
# Deploy (or upgrade) the whole system on the cluster with images tagged TAG, then wait for the rollout.
set -euo pipefail
TAG=${1:-$(git rev-parse --short=7 HEAD)}
NS=idea-validator
python3 scripts/sync_configmap.py --check
OVERLAY=${OVERLAY:-k8s/overlays/local}
cd "$OVERLAY"
for img in gateway orchestrator verdict scorer tools scouts kb analyst ideation validators critic agentops ingestion evaluation ui; do kustomize edit set image "localhost:5001/$img=localhost:5001/$img:$TAG"; done
cd - >/dev/null
DEPLOYS="agentops verdict scorer tools kb analyst ideation validators critic scouts orchestrator gateway ui"
if [ "$OVERLAY" = "k8s/overlays/local" ] && [ -f models/scorer-q4_k_m.gguf ]; then   # fine-tuned model available → deploy it too (M10)
  (cd k8s/overlays/local-model && kustomize edit set image "localhost:5001/model-server=localhost:5001/model-server:$TAG")
  OVERLAY=k8s/overlays/local-model
  DEPLOYS="model-server $DEPLOYS"
fi
kubectl -n $NS delete job migrate kb-load-snapshot --ignore-not-found
kubectl apply -k $OVERLAY
kubectl -n $NS wait --for=condition=complete job/migrate --timeout=180s
kubectl -n $NS wait --for=condition=complete job/kb-load-snapshot --timeout=900s || echo "snapshot load still running"
for d in $DEPLOYS; do kubectl -n $NS rollout status deploy/$d --timeout=240s; done
kubectl -n $NS get pods -o wide
