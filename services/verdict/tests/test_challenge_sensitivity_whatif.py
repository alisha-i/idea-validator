"""Challenge adjustments, the 14 sensitivity runs and what-would-make-GO."""

import pytest

from contracts import Dimension, Stability, VerdictLabel
from src.engine import apply_challenges, apply_change, decide, shift_weight, weights_for

from .conftest import make_req

D = Dimension


# ---- challenge ---------------------------------------------------------------
def test_one_accepted_objection_lowers_score_half_and_conf_point_one(cfg):
    req = make_req([4] * 6, objections=["demand"])
    out = {s.dimension: s for s in apply_challenges(req.scores, req.accepted_objections, cfg)}
    assert out[D.DEMAND_PAIN].score == 3.5
    assert out[D.DEMAND_PAIN].confidence == pytest.approx(0.7)
    assert out[D.COMPETITION].score == 4


def test_penalty_is_capped_at_one_point(cfg):
    req = make_req([4] * 6, objections=["risk", "risk", "risk"])
    out = {s.dimension: s for s in apply_challenges(req.scores, req.accepted_objections, cfg)}
    assert out[D.RISK].score == 3.0
    assert out[D.RISK].confidence == pytest.approx(0.5)


def test_challenge_can_change_verdict(cfg):
    before = decide(make_req([3.5] * 6), cfg)          # 70 → GO
    after = decide(make_req([3.5] * 6, objections=["feasibility"]), cfg)
    assert before.verdict == VerdictLabel.GO
    assert after.verdict == VerdictLabel.PIVOT


def test_no_objections_leaves_scores_unchanged(cfg):
    req = make_req([4] * 6)
    assert apply_challenges(req.scores, [], cfg) == req.scores


# ---- sensitivity -------------------------------------------------------------
def test_shift_weight_keeps_total_and_proportions(cfg):
    w = weights_for(make_req([4] * 6).profile, cfg)
    for d in D:
        for f in (0.2, -0.2):
            w2 = shift_weight(w, d, f)
            assert sum(w2.values()) == pytest.approx(100)
            assert w2[d] == pytest.approx(w[d] * (1 + f))


def test_sensitivity_has_14_runs_and_clear_idea_is_stable(cfg):
    v = decide(make_req([4.5] * 6), cfg)
    assert v.sensitivity.runs == 14
    assert v.sensitivity.flipped == 0
    assert v.stability == Stability.STABLE


def test_sensitivity_moves_least_confident_score(cfg):
    conf = {"demand": .9, "competition": .9, "differentiation": .9, "feasibility": .3, "risk": .9, "learning": .9}
    v = decide(make_req([3.6] * 6, conf=conf), cfg)  # 72 → GO; feasibility −1 → 67 → PIVOT
    assert v.stability == Stability.BORDERLINE
    assert any(r.label.startswith("feasibility score -1") for r in v.sensitivity.flips)


def test_no_sensitivity_when_a_gate_decides(cfg):
    v = decide(make_req([4] * 6, blockers=["illegal"]), cfg)
    assert v.sensitivity.runs == 0


# ---- what would make this GO ------------------------------------------------
def test_pivot_gets_suggestions_that_really_reach_go(cfg):
    req = make_req([3.0] * 6)  # 60 → PIVOT
    v = decide(req, cfg)
    assert v.verdict == VerdictLabel.PIVOT
    assert v.what_would_make_go
    top = v.what_would_make_go[0]
    assert top.new_verdict == VerdictLabel.GO
    # applying the suggestion through the engine reproduces the claimed result (version 2)
    v2 = decide(apply_change(req, top), cfg)
    assert v2.verdict == VerdictLabel.GO and v2.version == 2
    assert v2.score == pytest.approx(top.new_score)


def test_suggestions_are_minimal(cfg):
    v = decide(make_req([3.0] * 6), cfg)
    # feasibility (weight 25) is the most efficient lever: +2.0 gives exactly 70 → but may be borderline;
    # whatever is returned first, no single-dimension change with a smaller delta reaches a stable GO.
    top = v.what_would_make_go[0]
    for c in v.what_would_make_go[1:]:
        if c.stable and c.new_verdict == VerdictLabel.GO:
            assert c.delta >= top.delta


def test_feasibility_gate_suggests_cutting_scope(cfg):
    req = make_req([4] * 6, estimated_hours=300, team=1)
    v = decide(req, cfg)
    top = v.what_would_make_go[0]
    assert top.change.startswith("Cut scope by about 180 hours")
    assert top.new_verdict == VerdictLabel.GO
    v2 = decide(apply_change(req, top), cfg)
    assert v2.verdict == VerdictLabel.GO and v2.version == 2


def test_duplicate_gate_suggests_more_differentiation(cfg):
    v = decide(make_req([4, 4, 2.0, 4, 4, 4], duplicate="Trello"), cfg)
    assert any(c.dimension == D.DIFFERENTIATION for c in v.what_would_make_go)


def test_insufficient_evidence_suggests_deep_search(cfg):
    v = decide(make_req([4] * 6, n_sources=1, n_platforms=1), cfg)
    assert "Collect evidence" in v.what_would_make_go[0].change


def test_stable_go_needs_no_suggestions(cfg):
    assert decide(make_req([5] * 6), cfg).what_would_make_go == []
