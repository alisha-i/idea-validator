"""Nightly gate (Jenkins): compare the latest evaluation with the stored baseline; non-zero exit = regression.

Fails when agreement drops by more than 5 points, when false GOs increase, or when any behaviour check fails.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import BASELINE, read_json

AGREEMENT_TOLERANCE = 0.05


def compare(latest: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    problems = []
    a, b = latest["summary"], baseline["summary"]
    if a["agreement"] < b["agreement"] - AGREEMENT_TOLERANCE:
        problems.append(f"agreement dropped: {b['agreement']:.0%} → {a['agreement']:.0%}")
    if a["false_go"] > b["false_go"]:
        problems.append(f"more false GOs: {b['false_go']} → {a['false_go']}")
    for name, res in latest["behaviour"].items():
        if res["of"] and res["passed"] < res["of"]:
            problems.append(f"behaviour check failed: {name} {res['passed']}/{res['of']}")
    if latest.get("errors"):
        problems.append(f"{latest['errors']} idea(s) could not be evaluated")
    return problems


def check(latest_path: Path, baseline_path: Path = BASELINE) -> int:
    latest = read_json(latest_path)
    if not baseline_path.exists():
        print(f"no baseline at {baseline_path}; store one with: python -m evaluation baseline {latest_path}")
        return 0
    problems = compare(latest, read_json(baseline_path))
    s = latest["summary"]
    base = read_json(baseline_path)["summary"]
    print(f"agreement {s['agreement']:.0%}, false GO {s['false_go']} (baseline {base['agreement']:.0%}, {base['false_go']})")
    for p in problems:
        print("  ✘", p)
    print("EVALUATION OK" if not problems else "EVALUATION REGRESSED")
    return 1 if problems else 0
