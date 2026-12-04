#!/usr/bin/env bash
# Creates the local Kubernetes cluster: kind + Calico + local registry (localhost:5001) + ingress-nginx + metrics-server.
# Run from the repo root (Git Bash / WSL on Windows):  ./scripts/cluster_up.sh
set -euo pipefail
REG=kind-registry; REG_PORT=5001; CLUSTER=idea-validator

if [ "$(docker inspect -f '{{.State.Running}}' $REG 2>/dev/null || true)" != "true" ]; then
  docker run -d --restart=always -p "127.0.0.1:${REG_PORT}:5000" --network bridge --name $REG registry:2
fi
kind get clusters | grep -qx $CLUSTER || kind create cluster --config k8s/cluster/kind-config.yaml

# let the nodes pull from localhost:5001
for node in $(kind get nodes --name $CLUSTER); do
  docker exec "$node" mkdir -p "/etc/containerd/certs.d/localhost:${REG_PORT}"
  printf '[host."http://%s:5000"]\n' "$REG" | docker exec -i "$node" cp /dev/stdin "/etc/containerd/certs.d/localhost:${REG_PORT}/hosts.toml"
done
docker network connect kind $REG 2>/dev/null || true

echo "Installing Calico (enforces NetworkPolicy)…"
kubectl apply -f https://raw.githubusercontent.com/projectcalico/calico/v3.29.1/manifests/calico.yaml
kubectl -n kube-system rollout status ds/calico-node --timeout=300s

echo "Installing ingress-nginx and metrics-server…"
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/controller-v1.12.0/deploy/static/provider/kind/deploy.yaml
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.7.2/components.yaml
kubectl -n kube-system patch deploy metrics-server --type=json \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
kubectl -n ingress-nginx rollout status deploy/ingress-nginx-controller --timeout=300s

kubectl get ns idea-validator >/dev/null 2>&1 || kubectl create ns idea-validator
if ! kubectl -n idea-validator get secret app-secrets >/dev/null 2>&1; then
  PW=$(openssl rand -hex 16)
  kubectl -n idea-validator create secret generic app-secrets \
    --from-literal=POSTGRES_PASSWORD="$PW" \
    --from-literal=DATABASE_URL="postgresql+asyncpg://app:${PW}@postgres:5432/app" \
    --from-literal=KB_DATABASE_URL="postgresql://app:${PW}@postgres:5432/kb" \
    --from-literal=GITHUB_TOKEN="${GITHUB_TOKEN:-}" \
    --from-literal=REDDIT_CLIENT_ID="${REDDIT_CLIENT_ID:-}" --from-literal=REDDIT_CLIENT_SECRET="${REDDIT_CLIENT_SECRET:-}" \
    --from-literal=PRODUCT_HUNT_TOKEN="${PRODUCT_HUNT_TOKEN:-}" --from-literal=HOSTED_API_KEY="${HOSTED_API_KEY:-}" --from-literal=LLM_API_KEY="${LLM_API_KEY:-}" \
    --from-literal=JWT_SECRET="$(openssl rand -hex 32)" \
    --from-literal=INTERNAL_TOKEN="$(openssl rand -hex 24)"
  echo "Created app-secrets (random passwords; API keys from your shell env, never committed)."
fi
echo "Cluster ready. Next: ./scripts/deploy.sh   (or let Jenkins do it)"
