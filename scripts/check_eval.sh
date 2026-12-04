#!/usr/bin/env bash
# Nightly (Jenkins): run the evaluation Job in the cluster; it gates against eval/baseline_eval.json itself.
# A regression (agreement −5 points, more false GOs, any failed behaviour check) fails the Job → this script → Jenkins.
set -euo pipefail
NS=idea-validator
TAG=${1:-${TAG:-dev}}
kubectl -n $NS delete job eval --ignore-not-found
sed "s|localhost:5001/evaluation:dev|localhost:5001/evaluation:$TAG|" k8s/jobs/eval-job.yaml | kubectl apply -n $NS -f -
if kubectl -n $NS wait --for=condition=complete job/eval --timeout=1800s; then
  kubectl -n $NS logs job/eval | tail -n 50
  echo "nightly evaluation passed"
else
  kubectl -n $NS logs job/eval | tail -n 80 || true
  echo "nightly evaluation FAILED (or timed out)"; exit 1
fi
