"""Verdict Engine core (M11) — pure, deterministic functions. No LLM, no I/O.

Decision flow (D §5, Fig. 4):
  1. apply critic-accepted challenges          (D §5.3 "Challenge")
  2. hard gates: evidence → feasibility → risk → duplicate (a failed gate decides)
  3. overall confidence < min → INSUFFICIENT_EVIDENCE
  4. weighted score → GO / PIVOT / NO-GO (floor rule on first five dimensions)
  5. sensitivity (14 runs) → STABLE / BORDERLINE
  6. what-would-make-GO (smallest change)

Same input + same config ⇒ same output.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from contracts import (
    DIMENSION_ORDER,
    FLOOR_DIMENSIONS,
    Dimension,
    DimensionScore,
    Gates,
    GateStatus,
    IdeaFacts,
    Sensitivity,
    SensitivityRun,
    Stability,
    StudentProfile,
    Thresholds,
    Verdict,
    VerdictLabel,
    VerdictRequest,
)

from .config import EngineConfig, ThresholdCfg

Scores = dict[Dimension, float]
Weights = dict[Dimension, float]

_ROUND = 4  # scores are compared after rounding, so float noise never flips a verdict


# --------------------------------------------------------------------------- helpers
def weights_for(profile: StudentProfile, cfg: EngineConfig) -> Weights:
    row = cfg.weights[profile.goal]
    return {d: float(row[d.value]) for d in DIMENSION_ORDER}


def weighted_score(weights: Weights, scores: Scores) -> float:
    """Σ(weight × score) scaled to 0–100. Weights sum to 100 and scores are 0–5, so divide by 5."""
    total = sum(weights[d] * scores[d] for d in DIMENSION_ORDER)
    return round(total / 5.0, _ROUND)


def shift_weight(weights: Weights, dim: Dimension, factor: float) -> Weights:
    """Move one weight by ``factor`` (e.g. +0.2 / -0.2) and share the difference
    among the other weights in proportion to their size, so the total stays 100."""
    new_w = weights[dim] * (1 + factor)
    diff = new_w - weights[dim]
    others = {d: w for d, w in weights.items() if d != dim}
    other_total = sum(others.values())
    out: Weights = {}
    for d, w in weights.items():
        if d == dim:
            out[d] = new_w
        elif other_total > 0:
            out[d] = w - diff * (w / other_total)
        else:
            out[d] = w
    return out


def overall_confidence(confidences: dict[Dimension, float], n_sources: int, cfg: EngineConfig) -> float:
    c = cfg.confidence
    mean_conf = sum(confidences[d] for d in DIMENSION_ORDER) / len(DIMENSION_ORDER)
    value = c.mean_weight * mean_conf + c.sources_weight * min(1.0, n_sources / c.sources_for_full)
    return round(value, _ROUND)


def weakest_dimension(scores: Scores, weights: Weights) -> Dimension:
    """Lowest score; ties go to the dimension with the larger weight (bigger impact)."""
    return min(DIMENSION_ORDER, key=lambda d: (scores[d], -weights[d], DIMENSION_ORDER.index(d)))


def floor_breaches(scores: Scores, floor: float) -> list[Dimension]:
    return [d for d in FLOOR_DIMENSIONS if scores[d] < floor]


# --------------------------------------------------------------------------- challenge
def apply_challenges(
    scores: list[DimensionScore], accepted: list[Dimension], cfg: EngineConfig
) -> list[DimensionScore]:
    """Each critic-accepted objection lowers the matching score by 0.5 (max 1.0 total)
    and its confidence by 0.1. Unsupported objections never reach the engine."""
    ch = cfg.challenge
    counts: dict[Dimension, int] = {}
    for d in accepted:
        counts[d] = counts.get(d, 0) + 1
    out: list[DimensionScore] = []
    for s in scores:
        n = counts.get(s.dimension, 0)
        if n == 0:
            out.append(s)
            continue
        penalty = min(ch.max_score_penalty, n * ch.score_penalty)
        out.append(
            s.model_copy(
                update={
                    "score": max(0.0, round(s.score - penalty, _ROUND)),
                    "confidence": max(0.0, round(s.confidence - n * ch.confidence_penalty, _ROUND)),
                }
            )
        )
    return out


# --------------------------------------------------------------------------- gates
@dataclass
class GateResult:
    gates: Gates
    reasons: dict[str, str] = field(default_factory=dict)
    verdict: VerdictLabel | None = None  # set when a gate decided the verdict
    missing: list[str] = field(default_factory=list)


def check_gates(profile: StudentProfile, scores: Scores, facts: IdeaFacts, cfg: EngineConfig) -> GateResult:
    g = cfg.gates
    gates = Gates()
    res = GateResult(gates=gates)

    # 1. Evidence gate
    missing: list[str] = []
    if facts.n_sources < g.evidence_min_sources:
        missing.append(f"only {facts.n_sources} independent source(s); need at least {g.evidence_min_sources}")
    if facts.n_platforms < g.evidence_min_platforms:
        missing.append(f"only {facts.n_platforms} platform(s); need at least {g.evidence_min_platforms}")
    if missing:
        gates.evidence = GateStatus.FAIL
        res.reasons["evidence"] = "; ".join(missing)
        res.missing = missing + list(facts.missing)
        res.verdict = VerdictLabel.INSUFFICIENT_EVIDENCE
        return res
    gates.evidence = GateStatus.PASS
    res.reasons["evidence"] = f"{facts.n_sources} sources on {facts.n_platforms} platforms"

    # 2. Feasibility gate
    available = profile.available_hours
    if facts.estimated_hours > available:
        gap = facts.estimated_hours - available
        gates.feasibility = GateStatus.FAIL
        res.reasons["feasibility"] = (
            f"estimated {facts.estimated_hours:.0f} h but only {available:.0f} h available "
            f"(gap {gap:.0f} h)"
        )
        res.verdict = VerdictLabel.NO_GO
        return res
    gates.feasibility = GateStatus.PASS
    res.reasons["feasibility"] = f"estimated {facts.estimated_hours:.0f} h fits {available:.0f} h available"

    # 3. Risk gate
    if facts.risk_blockers:
        gates.risk = GateStatus.FAIL
        res.reasons["risk"] = "blocker: " + "; ".join(facts.risk_blockers)
        res.verdict = VerdictLabel.NO_GO
        return res
    gates.risk = GateStatus.PASS
    res.reasons["risk"] = "no legal or safety blocker found"

    # 4. Duplicate gate (passes anyway if Differentiation ≥ override)
    diff = scores[Dimension.DIFFERENTIATION]
    if facts.duplicate_product and diff < g.duplicate_differentiation_override:
        gates.duplicate = GateStatus.FAIL
        res.reasons["duplicate"] = (
            f"'{facts.duplicate_product}' already offers the same core features for the same user "
            f"(differentiation {diff:.1f} < {g.duplicate_differentiation_override:.1f})"
        )
        res.verdict = VerdictLabel.NO_GO
        return res
    gates.duplicate = GateStatus.PASS
    res.reasons["duplicate"] = (
        f"similar product '{facts.duplicate_product}' exists but differentiation is {diff:.1f}"
        if facts.duplicate_product
        else "no same-user clone found"
    )
    return res


# --------------------------------------------------------------------------- classification
def classify(score: float, scores: Scores, weights: Weights,
             th: Thresholds | ThresholdCfg) -> tuple[VerdictLabel, Dimension]:
    T_go, T_no, floor = th.T_go, th.T_no, th.floor
    weakest = weakest_dimension(scores, weights)
    breaches = floor_breaches(scores, floor)
    if score >= T_go and not breaches:
        return VerdictLabel.GO, weakest
    if score >= T_no:
        if breaches:
            weakest = min(breaches, key=lambda d: (scores[d], -weights[d]))
        return VerdictLabel.PIVOT, weakest
    return VerdictLabel.NO_GO, weakest


def label_for(
    profile: StudentProfile, scores: Scores, weights: Weights, facts: IdeaFacts, cfg: EngineConfig
) -> tuple[VerdictLabel, float]:
    """Score-dependent part of the decision (duplicate gate + thresholds), used by sensitivity/what-if.
    Confidence is unaffected by score shifts, so it is checked once in ``decide``."""
    gate = check_gates(profile, scores, facts, cfg)
    s = weighted_score(weights, scores)
    if gate.verdict is not None:
        return gate.verdict, s
    label, _ = classify(s, scores, weights, cfg.thresholds)
    return label, s


# --------------------------------------------------------------------------- sensitivity
def sensitivity(
    profile: StudentProfile,
    scores: Scores,
    confidences: dict[Dimension, float],
    weights: Weights,
    facts: IdeaFacts,
    base: VerdictLabel,
    cfg: EngineConfig,
) -> Sensitivity:
    """Recompute with each weight ±20 % (12 runs) and the least-confident score ±1 (2 runs)."""
    sc = cfg.sensitivity
    runs: list[SensitivityRun] = []
    for d in DIMENSION_ORDER:
        for sign in (+1, -1):
            w2 = shift_weight(weights, d, sign * sc.weight_delta)
            label, s = label_for(profile, scores, w2, facts, cfg)
            pct = int(round(sc.weight_delta * 100))
            runs.append(
                SensitivityRun(
                    label=f"{d.value} weight {'+' if sign > 0 else '-'}{pct}% ({weights[d]:g}→{w2[d]:g})",
                    score=s,
                    verdict=label,
                )
            )
    # least confident dimension; ties → larger weight, then canonical order
    lc = min(DIMENSION_ORDER, key=lambda d: (confidences[d], -weights[d], DIMENSION_ORDER.index(d)))
    for sign in (+1, -1):
        s2 = dict(scores)
        s2[lc] = min(5.0, max(0.0, scores[lc] + sign * sc.score_delta))
        label, s = label_for(profile, s2, weights, facts, cfg)
        runs.append(
            SensitivityRun(
                label=f"{lc.value} score {'+' if sign > 0 else '-'}{sc.score_delta:g} ({scores[lc]:g}→{s2[lc]:g})",
                score=s,
                verdict=label,
            )
        )
    flips = [r for r in runs if r.verdict != base]
    return Sensitivity(runs=len(runs), flipped=len(flips), flips=flips)


# --------------------------------------------------------------------------- decision
@dataclass
class Prepared:
    profile: StudentProfile
    facts: IdeaFacts
    scores_list: list[DimensionScore]
    scores: Scores
    confidences: dict[Dimension, float]
    weights: Weights
    abstained: list[Dimension]


def prepare(req: VerdictRequest, cfg: EngineConfig) -> Prepared:
    adjusted = apply_challenges(req.scores, req.accepted_objections, cfg)
    by_dim = {s.dimension: s for s in adjusted}
    abstained = [d for d in DIMENSION_ORDER if by_dim[d].abstained]
    scores: Scores = {}
    confs: dict[Dimension, float] = {}
    for d in DIMENSION_ORDER:
        s = by_dim[d]
        if s.abstained:
            scores[d] = cfg.gates.abstained_neutral_score
            confs[d] = 0.0
        else:
            scores[d] = float(s.score)
            confs[d] = float(s.confidence)
    ordered = [by_dim[d] for d in DIMENSION_ORDER]
    return Prepared(req.profile, req.facts, ordered, scores, confs, weights_for(req.profile, cfg), abstained)


def decide(req: VerdictRequest, cfg: EngineConfig, with_whatif: bool = True) -> Verdict:
    p = prepare(req, cfg)
    th = Thresholds(**cfg.thresholds.model_dump())
    base = Verdict(
        idea_id=req.idea_id,
        version=req.version,
        run_id=req.run_id,
        verdict=VerdictLabel.INSUFFICIENT_EVIDENCE,
        weights={d.value: p.weights[d] for d in DIMENSION_ORDER},
        thresholds=th,
        scores=p.scores_list,
        versions={
            "engine": cfg.engine_version,
            "rubrics": cfg.rubric_set_version,
            "profile_weights": cfg.weights_version,
        },
    )
    base.confidence = overall_confidence(p.confidences, p.facts.n_sources, cfg)

    # Too many abstentions → we don't know enough to score.
    if len(p.abstained) > cfg.gates.max_abstained_dimensions:
        base.verdict = VerdictLabel.INSUFFICIENT_EVIDENCE
        base.missing = [f"no evidence-backed score for {d.value}" for d in p.abstained] + list(p.facts.missing)
        base.reason = "Too many dimensions could not be scored from evidence; the engine abstains."
        base.gates = Gates()
        return _finish(base, req, cfg, with_whatif)

    gate = check_gates(p.profile, p.scores, p.facts, cfg)
    base.gates = gate.gates
    base.gate_reasons = gate.reasons
    if gate.verdict is not None:
        base.verdict = gate.verdict
        base.missing = gate.missing
        failed = next(k for k, v in gate.gates.model_dump().items() if v == GateStatus.FAIL)
        base.reason = f"{failed.capitalize()} gate failed: {gate.reasons[failed]}"
        return _finish(base, req, cfg, with_whatif)

    if base.confidence < cfg.confidence.min_overall:
        base.verdict = VerdictLabel.INSUFFICIENT_EVIDENCE
        base.missing = [
            f"overall confidence {base.confidence:.2f} is below {cfg.confidence.min_overall:.2f}"
        ] + [f"no evidence-backed score for {d.value}" for d in p.abstained] + list(p.facts.missing)
        base.reason = "Confidence too low; the engine abstains instead of guessing."
        return _finish(base, req, cfg, with_whatif)

    score = weighted_score(p.weights, p.scores)
    label, weakest = classify(score, p.scores, p.weights, th)
    base.score = score
    base.verdict = label
    base.weakest_dimension = weakest
    base.missing = [f"no evidence-backed score for {d.value} (neutral score used)" for d in p.abstained]

    sens = sensitivity(p.profile, p.scores, p.confidences, p.weights, p.facts, label, cfg)
    base.sensitivity = sens
    base.stability = Stability.BORDERLINE if sens.flipped else Stability.STABLE

    if label == VerdictLabel.GO:
        base.reason = f"Score {score:.1f} ≥ {th.T_go:g} with no dimension below the floor."
    elif label == VerdictLabel.PIVOT:
        breaches = floor_breaches(p.scores, th.floor)
        why = (
            f"{weakest.value} is below the floor ({p.scores[weakest]:.1f} < {th.floor:g})"
            if breaches
            else f"score {score:.1f} is between {th.T_no:g} and {th.T_go:g}"
        )
        base.reason = f"PIVOT: {why}. Weakest dimension: {weakest.value}."
    else:
        base.reason = f"Score {score:.1f} is below {th.T_no:g}."
    if base.stability == Stability.BORDERLINE:
        base.reason += f" BORDERLINE: {sens.flipped} of {sens.runs} sensitivity runs flip the verdict."
    return _finish(base, req, cfg, with_whatif)


def _finish(v: Verdict, req: VerdictRequest, cfg: EngineConfig, with_whatif: bool) -> Verdict:
    if with_whatif and not (v.verdict == VerdictLabel.GO and v.stability == Stability.STABLE):
        from .whatif import what_would_make_go  # local import avoids a cycle

        v.what_would_make_go = what_would_make_go(req, cfg)
    return v
