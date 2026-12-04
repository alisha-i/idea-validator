"""Evidence retrieval + computed features (numbers calculated in code, D §5.1).

Evidence comes from M6 (hybrid search) when ``KB_URL`` is set; otherwise from the bundled
snapshot so the system still runs offline (Guide §5: keep a snapshot of card data).
Features feed both the scorers and the gates of M11.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from common.features import COMPLAINT, STOP, compute_features, duplicate_of, estimate_hours, risk_blockers, tokens
from contracts import EvidenceItem

SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "snapshot.jsonl"


@lru_cache(maxsize=1)
def load_snapshot() -> list[dict[str, Any]]:
    if not SNAPSHOT.exists():
        return []
    return [json.loads(line) for line in SNAPSHOT.read_text(encoding="utf-8").splitlines() if line.strip()]


def snapshot_search(query: str, k: int = 12, niche: str | None = None) -> list[dict[str, Any]]:
    """Keyword-overlap retrieval over the snapshot (the real hybrid search lives in M6)."""
    q = tokens(query)
    scored = []
    for card in load_snapshot():
        if niche and niche.lower() not in [t.lower() for t in card.get("niche_tags", [])]:
            continue
        text = " ".join([card["name"], card.get("summary", ""), card.get("problem", ""), " ".join(card.get("quotes", []))])
        overlap = len(q & tokens(text))
        if overlap:
            scored.append((overlap, card))
    scored.sort(key=lambda t: (-t[0], t[1]["id"]))
    out = []
    for score, card in scored[:k]:
        for i, quote in enumerate(card.get("quotes") or [card.get("summary", "")]):
            out.append(
                {
                    "evidence_id": f"{card['id']}#c{i}",
                    "card_id": card["id"],
                    "quote": quote,
                    "source": card["source"],
                    "url": card["url"],
                    "name": card["name"],
                    "niche_tags": card.get("niche_tags", []),
                    "relevance": score,
                    "summary": card.get("summary", ""),
                }
            )
    return out


def to_items(raw: list[dict[str, Any]]) -> list[EvidenceItem]:
    items = []
    for r in raw:
        try:
            items.append(EvidenceItem.model_validate(r))
        except Exception:
            continue  # malformed evidence is dropped, never invented
    return items


__all__ = [
    "COMPLAINT",
    "STOP",
    "compute_features",
    "duplicate_of",
    "estimate_hours",
    "risk_blockers",
    "snapshot_search",
    "to_items",
    "tokens",
    "load_snapshot",
]
