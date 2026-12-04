#!/usr/bin/env bash
# Smoke test against the cluster through the ingress (or API_URL if set).
set -euo pipefail
API=${API_URL:-http://localhost:8088/api}
python3 -m pip install -q httpx==0.28.1 >/dev/null 2>&1 || true
python3 scripts/smoke_test.py --api "$API"
