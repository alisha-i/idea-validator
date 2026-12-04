from __future__ import annotations

import pytest

from contracts import DIMENSION_ORDER, Dimension, DimensionScore, Goal, IdeaFacts, StudentProfile, VerdictRequest
from src.engine import get_config

D = Dimension
NAMES = {
    "demand": D.DEMAND_PAIN, "competition": D.COMPETITION, "differentiation": D.DIFFERENTIATION,
    "feasibility": D.FEASIBILITY, "risk": D.RISK, "learning": D.LEARNING,
}


@pytest.fixture(scope="session")
def cfg():
    return get_config()


def make_req(
    scores: dict[str, float] | list[float],
    goal: Goal = Goal.PORTFOLIO,
    conf: float | dict[str, float] = 0.8,
    n_sources: int = 5,
    n_platforms: int = 3,
    estimated_hours: float = 100,
    hours_per_week: float = 10,
    weeks: int = 12,
    team: int = 2,
    blockers: list[str] | None = None,
    duplicate: str | None = None,
    abstain: list[str] | None = None,
    objections: list[str] | None = None,
) -> VerdictRequest:
    if isinstance(scores, list):
        scores = dict(zip(NAMES, scores, strict=False))
    abstain = abstain or []
    items = []
    for name, dim in NAMES.items():
        c = conf[name] if isinstance(conf, dict) else conf
        items.append(
            DimensionScore(
                dimension=dim, score=scores[name], confidence=c,
                evidence_ids=[] if name in abstain else ["card_a1#c0"],
                abstained=name in abstain,
            )
        )
    return VerdictRequest(
        idea_id="idea_1",
        profile=StudentProfile(user_id="u1", hours_per_week=hours_per_week, weeks_available=weeks,
                               team_size=team, goal=goal),
        scores=items,
        facts=IdeaFacts(n_sources=n_sources, n_platforms=n_platforms, estimated_hours=estimated_hours,
                        risk_blockers=blockers or [], duplicate_product=duplicate),
        accepted_objections=[NAMES[o] for o in (objections or [])],
    )


# Scores from the worked example (D §5.4)
WORKED = [3.5, 2.0, 3.0, 4.0, 3.5, 4.5]

__all__ = ["make_req", "WORKED", "DIMENSION_ORDER", "NAMES"]
