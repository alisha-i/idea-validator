#!/usr/bin/env bash
# Run every backend service natively (no Docker) for quick debugging — Linux / macOS / WSL / Git Bash.
# Needs: Postgres with pgvector on :5432 (databases "app" and "kb"), Redis on :6379, the repo venv active.
#
#   ./scripts/run_local.sh start     # starts 12 services on ports 8100-8111, logs in .run/logs
#   ./scripts/run_local.sh stop
#   python scripts/smoke_test.py --api http://127.0.0.1:8100
#
# Uses the light CI models (hash embedder, lexical reranker, heuristic scorer) so nothing is downloaded.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUN="$ROOT/.run"; mkdir -p "$RUN/logs"
PGUSER="${POSTGRES_USER:-app}"; PGPASS="${POSTGRES_PASSWORD:-app}"; PGHOST="${PGHOST:-127.0.0.1}"

declare -A PORT=([gateway]=8100 [verdict]=8101 [scorer]=8102 [orchestrator]=8103 [kb]=8104 [tools]=8105
                 [scouts]=8106 [analyst]=8107 [ideation]=8108 [validators]=8109 [critic]=8110 [agentops]=8111)
url() { echo "http://127.0.0.1:${PORT[$1]}"; }

export PYTHONPATH="$ROOT/libs/contracts:$ROOT/libs/common:$ROOT/libs/kbcore"
export DATABASE_URL="postgresql+asyncpg://$PGUSER:$PGPASS@$PGHOST:5432/app"
export KB_DATABASE_URL="postgresql://$PGUSER:$PGPASS@$PGHOST:5432/kb"
export REDIS_URL="redis://127.0.0.1:6379/0"
export INTERNAL_TOKEN="${INTERNAL_TOKEN:-dev-internal-token}" JWT_SECRET="${JWT_SECRET:-dev-jwt-secret-change-me}"
export EMBEDDER=hash RERANKER=lexical SCORER_MODE=heuristic
export VERDICT_URL=$(url verdict) SCORER_URL=$(url scorer) KB_URL=$(url kb) TOOLS_URL=$(url tools) \
       SCOUTS_URL=$(url scouts) ANALYST_URL=$(url analyst) IDEATION_URL=$(url ideation) \
       VALIDATORS_URL=$(url validators) CRITIC_URL=$(url critic) ORCHESTRATOR_URL=$(url orchestrator) AGENTOPS_URL=$(url agentops) \
       SELF_URL=$(url gateway) CORS_ORIGINS="http://localhost:5173,http://localhost:8080"

start() {
  (cd "$ROOT/services/gateway" && alembic upgrade head >/dev/null)
  for s in "${!PORT[@]}"; do
    ( cd "$ROOT/services/$s" && \
      REDIS_URL="redis://127.0.0.1:6379/$([ "$s" = tools ] && echo 1 || ([ "$s" = kb ] && echo 2 || echo 0))" \
      nohup python -m uvicorn src.main:app --host 127.0.0.1 --port "${PORT[$s]}" </dev/null >"$RUN/logs/$s.log" 2>&1 &
      echo $! >"$RUN/$s.pid" )
  done
  for s in "${!PORT[@]}"; do
    for _ in $(seq 1 40); do curl -sf "$(url "$s")/health" >/dev/null 2>&1 && break; sleep 0.5; done
    printf '%-13s %s  %s\n' "$s" "$(url "$s")" "$(curl -sf "$(url "$s")/health" >/dev/null 2>&1 && echo up || echo DOWN — see .run/logs/$s.log)"
  done
}
stop() { for f in "$RUN"/*.pid; do [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null || true; rm -f "$f"; done; echo stopped; }
case "${1:-start}" in start) start ;; stop) stop ;; *) echo "usage: $0 start|stop"; exit 2 ;; esac
