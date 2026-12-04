#!/usr/bin/env bash
# Guide §9.3 — prove the NetworkPolicy: a non-M5 pod cannot reach the internet, an M5 (app=tools) pod can.
set -uo pipefail
NS=idea-validator
TARGET=${1:-https://hacker-news.firebaseio.com/v0/maxitem.json}
run() { # $1 = label value
  kubectl -n $NS run "np-$1-$RANDOM" --rm -i --restart=Never --labels="app=$1" --image=curlimages/curl:8.11.1 \
    --command -- curl -s -m 8 -o /dev/null -w "%{http_code}" "$TARGET" 2>/dev/null
}
echo "From a non-M5 pod (app=orchestrator):"; out=$(run orchestrator); echo "  result: ${out:-blocked}"
echo "From an M5 pod (app=tools):";          ok=$(run tools);         echo "  result: ${ok:-blocked}"
if [[ "$out" =~ ^[23] ]]; then echo "FAIL: non-M5 pod reached the internet"; exit 1; fi
if [[ ! "$ok" =~ ^[23] ]]; then echo "FAIL: M5 pod could not reach the internet"; exit 1; fi
echo "PASS: only M5 has internet egress"
