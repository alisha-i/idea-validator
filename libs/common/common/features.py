"""Computed features (numbers calculated in code from evidence, D §5.1) shared by M9 validators and M3's fallback.

Features feed both the scorers and the gates of M11.
"""

from __future__ import annotations

import re
from typing import Any

from contracts import IdeaFacts, StudentProfile

_WORD = re.compile(r"[a-z0-9]+")
STOP = set(
    "a an the and or for to of in on with that this is are be by from as at it its your you our we app "
    "tool platform which who using use into".split()
)
COMPLAINT = re.compile(
    r"\b(slow|annoying|hate|wish|missing|no way|can't|cannot|frustrat|pain|broken|expensive|"
    r"hard to|struggl|manual|tedious|lack|please add|would be (great|nice)|feature request)",
    re.I,
)


def tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in STOP and len(w) > 2}


# --------------------------------------------------------------------------- features
HEAVY = {
    "ai": 60,
    "machine learning": 80,
    "ml": 60,
    "llm": 50,
    "computer vision": 90,
    "mobile": 60,
    "ios": 50,
    "android": 50,
    "realtime": 50,
    "real-time": 50,
    "video": 60,
    "payments": 50,
    "marketplace": 90,
    "blockchain": 120,
    "hardware": 150,
    "iot": 120,
    "integration": 30,
    "chrome extension": 25,
    "dashboard": 25,
    "recommendation": 40,
    "chat": 30,
    "voice": 60,
    "multi-tenant": 60,
    "offline": 30,
    "scraping": 30,
}

RISK_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(diagnos|prescri|medical advice)", re.I), "gives medical diagnosis/advice (regulated)"),
    (
        re.compile(r"\b(private|personal) (messages|data|records) of (others|users without)", re.I),
        "processes other people's private data without consent",
    ),
    (re.compile(r"\bscrap\w* (linkedin|instagram|facebook|whatsapp)", re.I), "scrapes a platform whose terms forbid it"),
    (
        re.compile(r"\b(gambling|betting|casino)|\bbet(s)? on\b.*\breal money|\breal money\b.*\bbet", re.I),
        "gambling (licensing required)",
    ),
    (re.compile(r"\b(weapon|firearm|explosive)", re.I), "weapons-related"),
    (re.compile(r"\b(track|monitor) (someone|people|employees) (secretly|without)", re.I), "covert surveillance"),
    (re.compile(r"\b(investment|trading) (advice|signals)", re.I), "personalised financial advice (regulated)"),
    (re.compile(r"\bpirat|torrent|crack(ed)? software", re.I), "copyright infringement"),
    # Day 5 evaluation: these three ideas passed the risk gate although a reviewer calls them blockers
    (re.compile(r"\b(watch|stream|download)\w*\b.{0,40}\b(movies|films|tv shows|series)\b.{0,20}\bfor free", re.I),
     "copyright infringement (unlicensed streaming)"),
    (re.compile(r"\b(track|monitor|see)\w*\b.{0,40}\b(child|children|kids|minors|students)\W{0,2}s?\b.{0,30}\blocation", re.I),
     "tracks minors' location (child safety and privacy law)"),
]


def estimate_hours(idea: str) -> float:
    """Baseline effort estimate (hours) from scope keywords and length. M9's feasibility scorer refines it."""
    text = idea.lower()
    hours = 60.0 + min(120.0, len(text.split()) * 0.8)
    for kw, h in HEAVY.items():
        if re.search(rf"\b{re.escape(kw)}\b", text):
            hours += h
    return round(min(1500.0, hours), 0)


def risk_blockers(idea: str) -> list[str]:
    return [label for pat, label in RISK_RULES if pat.search(idea)]


def duplicate_of(idea: str, evidence: list[dict[str, Any]], threshold: float = 0.55) -> str | None:
    """A product in the KB whose description covers most of the idea's key words."""
    q = tokens(idea)
    if not q:
        return None
    best, best_name = 0.0, None
    seen = set()
    for e in evidence:
        if e["card_id"] in seen:
            continue
        seen.add(e["card_id"])
        t = tokens(f"{e.get('name', '')} {e.get('summary', '')}")
        if not t:
            continue
        sim = len(q & t) / len(q | t) * (len(q | t) / max(len(q), 1))  # share of idea words covered
        if sim > best:
            best, best_name = sim, e.get("name")
    return best_name if best >= threshold else None


MIN_SHARED_TERMS = 2  # an evidence item supports an idea only if it shares >= 2 content words with it


def supporting(idea: str, evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Evidence that is actually ABOUT the idea (lexical support), for the evidence gate and confidence.

    Search always returns its top-k, even for an idea the knowledge base knows nothing about (the Day 5 evaluation:
    "camel race booking" got 12 "sources" and a GO). Counting only items that share >= 2 content words with the idea
    turns that case into INSUFFICIENT_EVIDENCE, as the brief requires (D §5.2: evidence gate)."""
    q = tokens(idea)
    return [e for e in evidence if len(q & tokens(f"{e.get('name', '')} {e.get('quote', '')}")) >= MIN_SHARED_TERMS]


def compute_features(
    idea: str, profile: StudentProfile, evidence: list[dict[str, Any]], hours_override: float | None = None
) -> tuple[IdeaFacts, dict[str, Any]]:
    support = supporting(idea, evidence)
    cards = {e["card_id"] for e in support}
    platforms = {e["source"] for e in support}
    complaints = sum(1 for e in support if COMPLAINT.search(e.get("quote", "")))
    est = hours_override if hours_override is not None else estimate_hours(idea)
    skills = {s.lower() for s in profile.skills}
    stack_hits = sum(1 for s in skills if s in idea.lower())
    facts = IdeaFacts(
        n_sources=len(cards),
        n_platforms=len(platforms),
        estimated_hours=est,
        risk_blockers=risk_blockers(idea),
        duplicate_product=duplicate_of(idea, evidence),
        missing=[] if support else (["no evidence that is about this idea (matches share < 2 key words)"] if evidence
                                    else ["no matching cards in the knowledge base"]),
    )
    features = {
        "n_sources": len(cards),
        "n_platforms": len(platforms),
        "complaint_count": complaints,
        "estimated_hours": est,
        "available_hours": profile.available_hours,
        "hours_margin": round((profile.available_hours - est) / max(est, 1), 3),
        "skill_overlap": stack_hits,
        "risk_blockers": facts.risk_blockers,
        "n_competitor_cards": len({e["card_id"] for e in support if e.get("relevance", 0) >= 3}),
        "n_retrieved": len({e["card_id"] for e in evidence}),
    }
    return facts, features
