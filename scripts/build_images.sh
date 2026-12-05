#!/usr/bin/env bash
# Build one image per module, tagged with the commit SHA (never only "latest"), and push to the local registry.
#   ./scripts/build_images.sh [TAG]      default TAG = short git SHA
set -euo pipefail
TAG=${1:-$(git rev-parse --short=7 HEAD)}
REG=${REGISTRY:-localhost:5001}
IMAGES="gateway orchestrator verdict scorer tools scouts kb analyst ideation validators critic agentops ingestion evaluation ui"
WM=${WITH_MODELS:-1}   # 0 = light images (hash embedder), e.g. for a laptop cluster
for svc in gateway orchestrator verdict scorer tools scouts kb analyst ideation validators critic agentops; do
  docker build --build-arg WITH_MODELS=$WM -f services/$svc/Dockerfile -t "$REG/$svc:$TAG" .
done
docker build --build-arg WITH_MODELS=$WM -f jobs/ingestion/Dockerfile -t "$REG/ingestion:$TAG" .
docker build -f jobs/evaluation/Dockerfile -t "$REG/evaluation:$TAG" .
docker build -t "$REG/ui:$TAG" services/ui
if [ -f models/scorer-q4_k_m.gguf ]; then   # M10 model server: weights come from the GitHub Release, never git
  docker build -f services/model-server/Dockerfile -t "$REG/model-server:$TAG" models
  IMAGES="$IMAGES model-server"
fi
if [ -n "${MINIKUBE_NODE:-}" ]; then   # minikube (docker driver): load straight into the node's image store
  for img in $IMAGES; do docker save "$REG/$img:$TAG" | docker exec -i "$MINIKUBE_NODE" docker load; done
elif [ "${PUSH:-1}" = "1" ]; then
  for img in $IMAGES; do docker push "$REG/$img:$TAG"; done
fi
echo "$TAG"
