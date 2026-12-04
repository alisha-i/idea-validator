#!/usr/bin/env python3
"""Replay a stored run (Guide §7.1): re-execute its decisions from the recorded tool/model outputs.

    python scripts/replay.py <run_id>                               # traces from M13 (AGENTOPS_URL)
    python scripts/replay.py <run_id> --file .run/traces/<run_id>.jsonl
    python scripts/replay.py <run_id> --verdict http://localhost:8101

No model, scout or search is called: the scores the scorers produced are in the trace (record ``verdict_request``),
so the replay feeds that exact input to M11 again. Because the verdict engine is deterministic, the replayed verdict,
score and stability must equal the recorded ones; any difference is printed and the exit code is 1.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx

FIELDS = ("verdict", "score", "stability")


def load(run_id: str, agentops: str, file: Path | None) -> list[dict[str, Any]]:
    if file:
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]
    r = httpx.get(f"{agentops}/runs/{run_id}/trace", timeout=10)
    r.raise_for_status()
    return r.json()["records"]


def timeline(records: list[dict[str, Any]]) -> list[str]:
    out = []
    for r in records:
        bits = [f"{r['step_id']:>3}", f"{r['kind']:<9}", f"{r['agent']:<20}", r.get("tool") or ""]
        if r.get("model"):
            bits.append(f"model={r['model']}")
        if r.get("cost_usd"):
            bits.append(f"${r['cost_usd']:.4f}")
        if r.get("error"):
            bits.append(f"ERROR {r['error']}")
        out.append("  ".join(bits))
    return out


def compare(recorded: dict[str, Any], replayed: dict[str, Any]) -> list[str]:
    diffs = []
    for k in FIELDS:
        a, b = recorded.get(k), replayed.get(k)
        if isinstance(a, float) or isinstance(b, float):
            same = a is not None and b is not None and abs(float(a) - float(b)) < 1e-9
        else:
            same = a == b
        if not same:
            diffs.append(f"{k}: recorded {a!r} → replayed {b!r}")
    return diffs


def replay(records: list[dict[str, Any]], verdict_url: str, client: httpx.Client | None = None) -> tuple[int, list[str]]:
    requests = [r for r in records if r.get("tool") == "verdict_request" and isinstance(r.get("input"), dict)]
    c = client or httpx.Client(timeout=20)
    problems: list[str] = []
    for r in requests:
        got = c.post(f"{verdict_url}/verdict", json=r["input"]).json()
        for d in compare(r.get("output") or {}, got):
            problems.append(f"step {r['step_id']}: {d}")
    return len(requests), problems


def main() -> int:
    ap = argparse.ArgumentParser(description="Replay a run from its trace")
    ap.add_argument("run_id")
    ap.add_argument("--agentops", default=os.environ.get("AGENTOPS_URL", "http://localhost:8090"))
    ap.add_argument("--verdict", default=os.environ.get("VERDICT_URL", "http://localhost:8101"))
    ap.add_argument("--file", type=Path)
    args = ap.parse_args()
    records = load(args.run_id, args.agentops, args.file)
    print(f"run {args.run_id}: {len(records)} trace records")
    print("\n".join(timeline(records)))
    n, problems = replay(records, args.verdict)
    if n == 0:
        print("\nno verdict_request record in this trace (run made before Day 5, or it stopped before the verdict)")
        return 1
    if problems:
        print(f"\nREPLAY MISMATCH in {len(problems)} field(s):\n  " + "\n  ".join(problems))
        return 1
    print(f"\nREPLAY MATCH: {n} verdict decision(s) re-executed from recorded scores, identical verdict / score / stability")
    return 0


if __name__ == "__main__":
    sys.exit(main())
