"""Rubric baseline scorer: turns computed features + evidence into a 0–5 score per dimension.

It is deterministic and cites only evidence it was given. It serves three purposes:
  1. lets the whole system run end to end before the fine-tuned model is ready,
  2. is the "base" row in the base / fine-tuned / hosted comparison table,
  3. is the last fallback if both the fine-tuned and the hosted model fail.
"""

from __future__ import annotations

import re
from typing import Any

COMPLAINT = re.compile(r"\b(slow|annoying|hate|wish|missing|no way|can't|cannot|frustrat|pain|broken|expensive|"
                       r"hard to|struggl|manual|tedious|lack|mess)", re.I)
SENSITIVE = re.compile(r"\b(health|medical|children|kids|minors|payment|bank|personal data|location|biometric)", re.I)
TECH = ["ai", "llm", "react", "kubernetes", "docker", "fastapi", "rag", "computer vision", "mobile", "flutter",
        "next.js", "graphql", "realtime", "websocket", "postgres", "machine learning"]


def _clip(x: float) -> float:
    return round(max(0.0, min(5.0, x)) * 2) / 2  # half-point steps like the rubric anchors


def score(dimension: str, idea: str, profile: dict[str, Any], evidence: list[dict[str, Any]],
          features: dict[str, Any]) -> dict[str, Any]:
    if not evidence:
        return {"dimension": dimension, "score": 0, "confidence": 0, "evidence_ids": [], "abstained": True,
                "reason": "no evidence available — abstaining"}
    ids = [e["evidence_id"] for e in evidence]
    complaints = [e for e in evidence if COMPLAINT.search(e.get("quote", ""))]
    competitors = [e for e in evidence if (e.get("relevance") or 0) >= 3]
    comp_cards = sorted({e["card_id"] for e in competitors})
    n_sources = int(features.get("n_sources", len({e["card_id"] for e in evidence})))
    n_platforms = int(features.get("n_platforms", len({e["source"] for e in evidence})))

    if dimension == "demand_pain":
        s = 1 + 0.4 * min(n_sources, 6) + 0.4 * min(n_platforms, 3) + 0.3 * min(len(complaints), 5)
        cite = [e["evidence_id"] for e in complaints[:4]] or ids[:2]
        conf = min(0.9, 0.35 + 0.07 * n_sources + 0.05 * len(complaints))
        reason = (f"{len(complaints)} complaint(s) across {n_sources} sources on {n_platforms} platforms "
                  f"({', '.join(cite[:3])})")
    elif dimension == "competition":
        table = {0: 4.5, 1: 4.0, 2: 3.5, 3: 2.5, 4: 2.0}
        s = table.get(len(comp_cards), 1.5)
        cite = [next(e["evidence_id"] for e in competitors if e["card_id"] == c) for c in comp_cards[:4]] or ids[:1]
        conf = 0.65 if comp_cards else 0.45
        names = sorted({e.get("name", e["card_id"]) for e in competitors})[:4]
        reason = (f"{len(comp_cards)} closely related product(s): {', '.join(names)}" if names
                  else "no closely related product found in the evidence")
    elif dimension == "differentiation":
        gap_quotes = [e for e in competitors if COMPLAINT.search(e.get("quote", ""))]
        s = 2.0 + 0.5 * min(len(gap_quotes), 5) - (1.0 if len(comp_cards) >= 4 else 0)
        cite = [e["evidence_id"] for e in gap_quotes[:4]] or ids[:1]
        conf = min(0.85, 0.4 + 0.08 * len(gap_quotes))
        reason = f"{len(gap_quotes)} complaint(s) about existing products show gaps to address"
    elif dimension == "feasibility":
        m = float(features.get("hours_margin", 0))
        s = 5 if m >= 1 else 4.5 if m >= 0.5 else 4 if m >= 0.2 else 3 if m >= 0 else 2 if m >= -0.3 else 1
        s += 0.5 if features.get("skill_overlap", 0) else 0
        cite = ids[:1]
        conf = 0.7
        est, avail = float(features.get("estimated_hours", 0)), float(features.get("available_hours", 0))
        reason = (f"estimated {est:.0f} h vs {avail:.0f} h "
                  f"available (margin {m:+.0%})")
    elif dimension == "risk":
        blockers = features.get("risk_blockers") or []
        sens = SENSITIVE.findall(idea)
        s = 0.5 if blockers else (3.0 if sens else 4.5)
        cite = ids[:1]
        conf = 0.6
        reason = ("blocker: " + "; ".join(blockers)) if blockers else (
            f"handles sensitive data ({', '.join(sorted(set(x.lower() for x in sens)))})" if sens
            else "no legal, privacy or platform-dependency concern found")
    elif dimension == "learning":
        skills = {x.lower() for x in profile.get("skills", [])}
        text = idea.lower()
        new = [t for t in TECH if re.search(rf"\b{re.escape(t)}\b", text) and t not in skills]
        s = 3.0 + 0.5 * min(len(new), 4) + (0.5 if profile.get("goal") == "portfolio" else 0)
        cite = ids[:1]
        conf = 0.55
        reason = f"new skills involved: {', '.join(new) or 'mostly familiar stack'}"
    else:
        raise ValueError(f"unknown dimension {dimension}")
    return {"dimension": dimension, "score": _clip(s), "confidence": round(conf, 2), "evidence_ids": cite,
            "features": features, "reason": reason, "abstained": False}
