#!/usr/bin/env bash
# Replay a stored run from its trace (M13). Usage: ./scripts/replay.sh <run_id>   (see scripts/replay.py --help)
set -euo pipefail
exec python3 "$(dirname "$0")/replay.py" "$@"
