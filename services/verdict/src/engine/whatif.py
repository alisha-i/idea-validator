"""What would make this GO? (D §5.3)

The engine searches for the *smallest* change that turns the verdict into a GO,
preferring changes that give a STABLE GO. Candidates:
  * gate fixes (cut scope to fit hours, raise differentiation over the duplicate bar,
    remove a risk blocker, collect the missing evidence);
  * single-dimension score increases in 0.5 steps;
  * if no single change works, pairs of dimensions.
Each candidate is evaluated by the full engine (gates, confidence, thresholds, sensitivity),
never estimated.
"""

from __future__ import annotations

from itertools import combinations

from contracts import (
    DIMENSION_ORDER,
    Dimension,
    DimensionScore,
    IdeaFacts,
    Stability,
    VerdictLabel,
    VerdictRequest,
    WhatIfChange,
)

from .config import EngineConfig
from .core import decide, prepare


def _with_scores(req: VerdictRequest, adjusted: list[DimensionScore], changes: dict[Dimension, float]) -> VerdictRequest:
    new_scores = [
        s.model_copy(update={"score": changes[s.dimension]}) if s.dimension in changes else s for s in adjusted
    ]
    return req.model_copy(update={"scores": new_scores, "accepted_objections": []})


def _eval(req: VerdictRequest, cfg: EngineConfig) -> tuple[VerdictLabel, float | None, bool]:
    v = decide(req, cfg, with_whatif=False)
    return v.verdict, v.score, v.stability == Stability.STABLE


def _hint(cfg: EngineConfig, d: Dimension) -> str:
    h = cfg.hints.get(d.value)
    return f" — e.g. {h}" if h else ""


def what_would_make_go(req: VerdictRequest, cfg: EngineConfig) -> list[WhatIfChange]:
    base_label, _, base_stable = _eval(req, cfg)
    if base_label == VerdictLabel.GO and base_stable:
        return []

    p = prepare(req, cfg)
    adjusted = p.scores_list  # challenge penalties already applied
    base_req = req.model_copy(update={"scores": adjusted, "accepted_objections": []})
    out: list[WhatIfChange] = []

    # ---- gate fixes ------------------------------------------------------------------
    facts = req.facts
    g = cfg.gates
    if facts.n_sources < g.evidence_min_sources or facts.n_platforms < g.evidence_min_platforms:
        need_s = max(0, g.evidence_min_sources - facts.n_sources)
        need_p = max(0, g.evidence_min_platforms - facts.n_platforms)
        f2 = facts.model_copy(
            update={"n_sources": max(facts.n_sources, g.evidence_min_sources),
                    "n_platforms": max(facts.n_platforms, g.evidence_min_platforms)}
        )
        lab, sc, st = _eval(base_req.model_copy(update={"facts": f2}), cfg)
        parts = []
        if need_s:
            parts.append(f"{need_s} more independent source(s)")
        if need_p:
            parts.append(f"{need_p} more platform(s)")
        out.append(WhatIfChange(change="Collect evidence from " + " and ".join(parts) + " (deep search)",
                                delta=float(need_s + need_p), new_score=sc, new_verdict=lab, stable=st,
                                apply_facts={"n_sources": f2.n_sources, "n_platforms": f2.n_platforms}))
    elif facts.estimated_hours > req.profile.available_hours:
        gap = facts.estimated_hours - req.profile.available_hours
        f2 = facts.model_copy(update={"estimated_hours": req.profile.available_hours})
        lab, sc, st = _eval(base_req.model_copy(update={"facts": f2}), cfg)
        out.append(WhatIfChange(
            change=f"Cut scope by about {gap:.0f} hours to fit your {req.profile.available_hours:.0f} available hours "
                   f"(smaller MVP, or more weeks / teammates)",
            dimension=Dimension.FEASIBILITY, delta=gap / 100.0, new_score=sc, new_verdict=lab, stable=st,
            apply_facts={"estimated_hours": f2.estimated_hours}))
    elif facts.risk_blockers:
        f2 = facts.model_copy(update={"risk_blockers": []})
        lab, sc, st = _eval(base_req.model_copy(update={"facts": f2}), cfg)
        out.append(WhatIfChange(change="Remove the blocker: " + "; ".join(facts.risk_blockers),
                                dimension=Dimension.RISK, delta=1.0, new_score=sc, new_verdict=lab, stable=st,
                                apply_facts={"risk_blockers": []}))

    # A failed evidence/feasibility/risk gate must be fixed first: score changes alone can't help.
    gates_block = bool(out)

    # ---- single-dimension score changes -------------------------------------------------
    step = cfg.whatif.step
    singles: list[WhatIfChange] = []
    if not gates_block:
        for d in DIMENSION_ORDER:
            if d in p.abstained:
                continue
            cur = p.scores[d]
            found_go: WhatIfChange | None = None
            k = 1
            while cur + k * step <= 5.0 + 1e-9:
                target = round(cur + k * step, 4)
                lab, sc, st = _eval(_with_scores(base_req, adjusted, {d: target}), cfg)
                if lab == VerdictLabel.GO:
                    ch = WhatIfChange(
                        change=f"Raise {d.value} from {cur:g} to {target:g}{_hint(cfg, d)}",
                        dimension=d, from_score=cur, to_score=target, delta=round(target - cur, 4),
                        new_score=sc, new_verdict=lab, stable=st, apply_scores={d.value: target},
                    )
                    if st:
                        found_go = ch
                        break
                    found_go = found_go or ch
                k += 1
            if found_go:
                singles.append(found_go)
    out.extend(singles)

    # ---- pairs (only if no single change reaches a stable GO) ---------------------------
    if cfg.whatif.try_pairs and not gates_block and not any(c.stable and c.new_verdict == VerdictLabel.GO for c in out):
        best: WhatIfChange | None = None
        dims = [d for d in DIMENSION_ORDER if d not in p.abstained]
        n = int(2.0 / step)
        combos = sorted(((i * step, j * step) for i in range(1, n + 1) for j in range(1, n + 1)),
                        key=lambda t: (t[0] + t[1], abs(t[0] - t[1])))
        for da, db in combos:
            for a, b in combinations(dims, 2):
                ta, tb = p.scores[a] + da, p.scores[b] + db
                if ta > 5 or tb > 5:
                    continue
                lab, sc, st = _eval(_with_scores(base_req, adjusted, {a: ta, b: tb}), cfg)
                if lab == VerdictLabel.GO and st:
                    best = WhatIfChange(
                        change=f"Raise {a.value} from {p.scores[a]:g} to {ta:g} and {b.value} from "
                               f"{p.scores[b]:g} to {tb:g}",
                        delta=round(da + db, 4), new_score=sc, new_verdict=lab, stable=True,
                        apply_scores={a.value: ta, b.value: tb},
                    )
                    break
            if best:
                break
        if best:
            out.append(best)

    def rank(c: WhatIfChange) -> tuple:
        is_go = c.new_verdict == VerdictLabel.GO
        return (not (is_go and c.stable), not is_go, c.delta, -(c.new_score or 0.0))

    out.sort(key=rank)
    return out[: cfg.whatif.max_suggestions]


def apply_change(req: VerdictRequest, change: WhatIfChange) -> VerdictRequest:
    """Build the version-N+1 request for a chosen suggestion (U7).

    In the full workflow the orchestrator re-runs the affected scorers with the changed idea text;
    this helper is the engine-side half: it applies the target scores / facts and bumps the version."""
    adjusted = prepare(req, _cfg_for_apply()).scores_list
    scores = [
        s.model_copy(update={"score": float(change.apply_scores[s.dimension.value])})
        if s.dimension.value in change.apply_scores else s
        for s in adjusted
    ]
    facts = req.facts.model_copy(update=change.apply_facts) if change.apply_facts else req.facts
    return req.model_copy(update={"scores": scores, "facts": facts, "accepted_objections": [],
                                  "version": req.version + 1})


def _cfg_for_apply() -> EngineConfig:
    from .config import get_config

    return get_config()


__all__ = ["what_would_make_go", "apply_change", "IdeaFacts"]
