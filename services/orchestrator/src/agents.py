"""Agent steps used by the workflows: the four parallel scorers (M9), the Skeptic (M8) and the
claim check (M12). Each step is traced; failures turn into abstentions, never invented scores."""

from __future__ import annotations

import asyncio
from typing import Any

from contracts import Dimension, DimensionScore, StudentProfile, TraceKind

from .clients import ServiceError, Services
from .config import get_settings
from .evidence import tokens
from .fsm import Context

# Four scorers run in parallel (D §4 M9). Competition & Differentiation share a scorer; the
# Feasibility scorer also judges Learning value (both are "for this student").
SCORER_GROUPS: dict[str, list[Dimension]] = {
    "demand_scorer": [Dimension.DEMAND_PAIN],
    "competition_scorer": [Dimension.COMPETITION, Dimension.DIFFERENTIATION],
    "feasibility_scorer": [Dimension.FEASIBILITY, Dimension.LEARNING],
    "risk_scorer": [Dimension.RISK],
}


def abstain(dim: Dimension, reason: str) -> DimensionScore:
    return DimensionScore(
        dimension=dim,
        score=0,
        confidence=0,
        evidence_ids=[],
        abstained=True,
        reason=reason,
        rubric_version=f"{dim.value}@{get_settings().rubric_set_version}",
        model="none",
    )


async def score_dimension(
    ctx: Context,
    services: Services,
    agent: str,
    dim: Dimension,
    idea: str,
    profile: StudentProfile,
    evidence: list[dict[str, Any]],
    features: dict[str, Any],
) -> DimensionScore:
    s = get_settings()
    valid_ids = {e["evidence_id"] for e in evidence}
    payload = {
        "dimension": dim.value,
        "rubric_version": f"{dim.value}@{s.rubric_set_version}",
        "idea": idea,
        "profile": profile.model_dump(mode="json"),
        "features": features,
        "evidence": [
            {k: e[k] for k in ("evidence_id", "card_id", "quote", "source", "url", "name", "relevance") if k in e}
            for e in evidence[:20]
        ],
    }
    if ctx.budget.would_exceed(s.score_cost_usd):
        return abstain(dim, "budget exhausted before scoring")
    async with ctx.tracer.span(
        agent, "score", input={"dimension": dim.value, "n_evidence": len(evidence)}, kind=TraceKind.LLM_CALL
    ) as span:
        try:
            raw, retries = await services.score(payload)
        except ServiceError as e:
            span["output"] = f"abstain: {e}"
            return abstain(dim, f"scorer unavailable: {e}")
        span["retries"] = retries
        span["model"] = raw.get("model")
        span["cost_usd"] = float(raw.get("cost_usd", 0.0))
        span["tokens_in"], span["tokens_out"] = int(raw.get("tokens_in", 0)), int(raw.get("tokens_out", 0))
        ctx.budget.charge(cost_usd=span["cost_usd"], tokens=span["tokens_in"] + span["tokens_out"], steps=0)
        try:
            score = DimensionScore.model_validate(
                {k: v for k, v in raw.items() if k not in ("cost_usd", "tokens_in", "tokens_out")}
            )
        except Exception as e:  # invalid output → abstain (scorer already retried + fell back)
            span["output"] = f"invalid scorer output: {e}"
            return abstain(dim, "scorer returned invalid output")
        # evidence rule: every cited id must exist in the evidence we gave the scorer
        real = [i for i in score.evidence_ids if i in valid_ids]
        if not score.abstained and not real:
            span["output"] = "abstain: cited ids not in evidence"
            return abstain(dim, "scorer cited evidence that does not exist")
        score = score.model_copy(update={"evidence_ids": real})
        span["output"] = {"score": score.score, "confidence": score.confidence, "evidence_ids": real}
    await ctx.cost_update()
    return score


async def run_scorers(
    ctx: Context,
    services: Services,
    idea: str,
    profile: StudentProfile,
    evidence: list[dict[str, Any]],
    features: dict[str, Any],
    only: set[Dimension] | None = None,
) -> dict[Dimension, DimensionScore]:
    """Run the scorer groups in parallel. ``only`` re-runs just the dimensions that changed."""

    async def group(agent: str, dims: list[Dimension]) -> list[DimensionScore]:
        out = []
        for d in dims:
            if only is not None and d not in only:
                continue
            out.append(await score_dimension(ctx, services, agent, d, idea, profile, evidence, features))
        return out

    results = await asyncio.gather(*(group(a, ds) for a, ds in SCORER_GROUPS.items()))
    return {s.dimension: s for batch in results for s in batch}


async def score_via_validators(
    ctx: Context,
    services: Services,
    idea: str,
    profile: StudentProfile,
    evidence: list[dict[str, Any]],
    only: set[Dimension] | None,
    hours_override: float | None,
) -> tuple[dict[Dimension, DimensionScore], dict[str, Any]]:
    """M9 runs the four scorers in parallel; here we only charge the budget and trace / stream each call."""
    niche = None
    try:
        matches = await services.match_niches(idea, k=1)
        niche = matches[0] if matches else None
    except Exception:  # the trend feature is optional
        niche = None
    payload = {
        "run_id": ctx.run_id,
        "idea": idea,
        "profile": profile.model_dump(mode="json"),
        "evidence": evidence[:40],
        "only": sorted(d.value for d in only) if only else None,
        "niche": niche,
        "hours_override": hours_override,
        "budget_usd": round(ctx.budget.remaining_usd, 6),
    }
    try:
        out = await services.score_all(payload)
    except ServiceError as e:
        ctx.data.setdefault("warnings", []).append(f"validators unavailable ({e}); scorers called directly")
        return await run_scorers(ctx, services, idea, profile, evidence, ctx.data.get("features", {}), only=only), {}
    for c in out.get("calls", []):
        await ctx.tracer.record(
            c["agent"],
            TraceKind.LLM_CALL,
            tool="score",
            model=c.get("model"),
            input={"dimension": c["dimension"]},
            output={"abstained": c.get("abstained")},
            cost_usd=c.get("cost_usd", 0.0),
            tokens_in=c.get("tokens", 0),
            latency_ms=c.get("latency_ms", 0),
            retries=c.get("retries", 0),
            error=c.get("error"),
        )
    for c in out.get("llm_calls", []):
        await ctx.tracer.record(
            c["agent"],
            TraceKind.LLM_CALL,
            tool=c.get("prompt"),
            model=c.get("model"),
            cost_usd=c.get("cost_usd", 0.0),
            error=c.get("error"),
        )
    ctx.budget.charge(cost_usd=float(out.get("cost_usd", 0.0)), steps=0)
    await ctx.cost_update()
    scores = {Dimension(s["dimension"]): DimensionScore.model_validate(s) for s in out.get("scores", [])}
    meta = {"facts": out.get("facts"), "features": out.get("features"), "estimate_by": out.get("estimate_by"), "niche": niche}
    return scores, meta


# --------------------------------------------------------------------------- skeptic + critic
def skeptic_objections(
    scores: dict[Dimension, DimensionScore], evidence: list[dict[str, Any]], features: dict[str, Any]
) -> list[dict[str, Any]]:
    """Rule-based Skeptic baseline: argue against optimistic scores using counter-evidence.
    (The LLM Skeptic in M8 replaces the wording; the evidence requirement stays.)"""
    objections: list[dict[str, Any]] = []
    comp = scores.get(Dimension.COMPETITION)
    competitor_cards = sorted({e["card_id"] for e in evidence if e.get("relevance", 0) >= 3})
    if comp and not comp.abstained and comp.score >= 3.0 and len(competitor_cards) >= 3:
        ids = [next(e["evidence_id"] for e in evidence if e["card_id"] == c) for c in competitor_cards[:3]]
        names = sorted({e.get("name", e["card_id"]) for e in evidence if e["card_id"] in competitor_cards[:3]})
        objections.append(
            {
                "dimension": Dimension.COMPETITION.value,
                "evidence_ids": ids,
                "claim": f"Several existing products already address this: {', '.join(names)}",
            }
        )
    dem = scores.get(Dimension.DEMAND_PAIN)
    if dem and not dem.abstained and dem.score >= 3.5 and features.get("complaint_count", 0) < 2:
        objections.append(
            {
                "dimension": Dimension.DEMAND_PAIN.value,
                "evidence_ids": [],
                "claim": "Few users actually complain about this problem",
            }
        )
    feas = scores.get(Dimension.FEASIBILITY)
    if feas and not feas.abstained and feas.score >= 3.5 and features.get("hours_margin", 1) < 0.15:
        objections.append(
            {
                "dimension": Dimension.FEASIBILITY.value,
                "evidence_ids": [],
                "claim": "The estimate leaves almost no margin in the student's hours",
            }
        )
    return objections


def builtin_check(claim: str, evidence_ids: list[str], evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """A claim is supported only if it cites existing evidence whose text overlaps the claim."""
    by_id = {e["evidence_id"]: e for e in evidence}
    cited = [by_id[i] for i in evidence_ids if i in by_id]
    if not cited:
        return {"supported": False, "reason": "no existing evidence cited"}
    ct = tokens(claim)
    overlap = max(
        (len(ct & tokens(f"{e.get('name', '')} {e.get('quote', '')} {e.get('summary', '')}")) for e in cited), default=0
    )
    if overlap == 0 and not any(e.get("name", "").lower() in claim.lower() for e in cited):
        return {"supported": False, "reason": "cited evidence does not mention the claim"}
    return {
        "supported": True,
        "reason": f"backed by {len(cited)} evidence item(s)",
        "evidence_ids": [e["evidence_id"] for e in cited],
    }


async def critic_check(
    ctx: Context, services: Services, claims: list[dict[str, Any]], evidence: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Ask M12 (or the built-in check) whether each claim is backed by its evidence."""
    async with ctx.tracer.span("critic", "check_claims", input={"n_claims": len(claims)}) as span:
        remote = None
        try:
            remote = await services.check({"claims": claims, "evidence": evidence[:40]})
        except ServiceError as e:
            span["retries"] = 1
            ctx.data.setdefault("warnings", []).append(f"critic unavailable, built-in check used: {e}")
        if remote and "results" in remote:
            results = remote["results"]
        else:
            results = [builtin_check(c["claim"], c.get("evidence_ids", []), evidence) for c in claims]
        out = [c | r for c, r in zip(claims, results, strict=False)]
        span["output"] = [{"dimension": o["dimension"], "supported": o["supported"]} for o in out]
    return out
