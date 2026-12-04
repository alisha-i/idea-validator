#!/usr/bin/env bash
# Build one image per module, tagged with the commit SHA (never only "latest"), and push to the local registry.
#   ./scripts/build_images.sh [TAG]      default TAG = short git SHA
set -euo pipefail
TAG=${1:-$(git rev-parse --short=7 HEAD)}
REG=${REGISTRY:-localhost:5001}
IMAGES="gateway orchestrator verdict scorer tools scouts kb analyst ideation validators critic agentops ingestion evaluation ui"
for svc in gateway orchestrator verdict scorer tools scouts kb analyst ideation validators critic agentops; do
  docker build -f services/$svc/Dockerfile -t "$REG/$svc:$TAG" .
done
docker build -f jobs/ingestion/Dockerfile -t "$REG/ingestion:$TAG" .
docker build -f jobs/evaluation/Dockerfile -t "$REG/evaluation:$TAG" .
docker build -t "$REG/ui:$TAG" services/ui
if [ -f models/scorer-q4_k_m.gguf ]; then   # M10 model server: weights come from the GitHub Release, never git
  docker build -f services/model-server/Dockerfile -t "$REG/model-server:$TAG" models
  IMAGES="$IMAGES model-server"
fi
if [ "${PUSH:-1}" = "1" ]; then
  for img in $IMAGES; do docker push "$REG/$img:$TAG"; done
fi
echo "$TAG"
