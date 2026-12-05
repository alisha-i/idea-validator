#!/usr/bin/env bash
# Load the SHA-tagged images into the minikube node (docker driver), whatever container runtime the node uses
# (minikube can run containerd instead of Docker inside the node, so `docker load` there may not exist).
#   bash scripts/load_into_minikube.sh <TAG>
set -euo pipefail
TAG=${1:?usage: load_into_minikube.sh TAG}
NODE=${MINIKUBE_NODE:-idea-validator}
REG=${REGISTRY:-localhost:5001}
for i in gateway orchestrator verdict scorer tools scouts kb analyst ideation validators critic agentops ingestion evaluation ui; do
  echo "loading $REG/$i:$TAG into $NODE"
  docker save "$REG/$i:$TAG" | docker exec -i "$NODE" sh -c \
    'if [ -S /var/run/docker.sock ]; then docker load; else ctr -n k8s.io images import --all-platforms -; fi'
done
