"""Verdict agreement metrics (D §5.4, Guide §7.4): pure functions, unit-tested.

False GO is reported separately because it is the expensive mistake: the system tells a student to build something a
careful reviewer would not.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

LABELS = ["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]


def confusion(pairs: list[tuple[str, str]]) -> dict[str, dict[str, int]]:
    """rows = expected (human), columns = predicted (system)."""
    m = {e: {p: 0 for p in LABELS} for e in LABELS}
    for expected, predicted in pairs:
        m.setdefault(expected, {p: 0 for p in LABELS})
        m[expected][predicted] = m[expected].get(predicted, 0) + 1
    return m


def summarize(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    n = len(pairs)
    agree = sum(1 for e, p in pairs if e == p)
    false_go = [(e, p) for e, p in pairs if p == "GO" and e != "GO"]
    missed_go = [(e, p) for e, p in pairs if e == "GO" and p != "GO"]
    per_label = {}
    for lab in LABELS:
        tp = sum(1 for e, p in pairs if e == lab and p == lab)
        pred = sum(1 for _, p in pairs if p == lab)
        actual = sum(1 for e, _ in pairs if e == lab)
        per_label[lab] = {
            "precision": round(tp / pred, 3) if pred else None,
            "recall": round(tp / actual, 3) if actual else None,
            "support": actual,
        }
    return {
        "n": n,
        "agreement": round(agree / n, 3) if n else 0.0,
        "false_go": len(false_go),
        "false_go_rate": round(len(false_go) / n, 3) if n else 0.0,
        "missed_go": len(missed_go),
        "predicted": dict(Counter(p for _, p in pairs)),
        "expected": dict(Counter(e for e, _ in pairs)),
        "per_label": per_label,
        "confusion": confusion(pairs),
    }


def objective(s: dict[str, Any], false_go_cost: float = 2.0) -> float:
    """What threshold tuning maximises: agreement, minus a penalty for every false GO (weighted ×2)."""
    return s["agreement"] - false_go_cost * s["false_go_rate"]


def confusion_markdown(s: dict[str, Any], title: str) -> str:
    short = {"GO": "GO", "PIVOT": "PIVOT", "NO-GO": "NO-GO", "INSUFFICIENT_EVIDENCE": "INSUFF."}
    lines = [
        f"**{title}** — agreement {s['agreement']:.0%} ({s['n']} ideas), false GO {s['false_go']}",
        "",
        "| expected ↓ / system → | " + " | ".join(short[x] for x in LABELS) + " |",
        "|---|" + "---|" * len(LABELS),
    ]
    for e in LABELS:
        lines.append(f"| {short[e]} | " + " | ".join(str(s["confusion"][e][p]) for p in LABELS) + " |")
    return "\n".join(lines)
