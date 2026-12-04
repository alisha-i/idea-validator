"""Golden test: the worked example from the project description (D §5.4) must reproduce exactly."""

import pytest

from contracts import Dimension, Stability, VerdictLabel
from src.engine import decide, shift_weight, weighted_score, weights_for

from .conftest import WORKED, make_req

D = Dimension


def test_step1_weighted_score_is_70_5_and_go(cfg):
    req = make_req(WORKED)
    w = weights_for(req.profile, cfg)
    scores = {s.dimension: s.score for s in req.scores}
    assert weighted_score(w, scores) == 70.5
    v = decide(req, cfg)
    assert v.score == 70.5
    assert v.verdict == VerdictLabel.GO
    assert all(g == "pass" for g in v.gates.model_dump(mode="json").values())


def test_step2_feasibility_weight_minus_20pct_flips_to_pivot_so_borderline(cfg):
    req = make_req(WORKED)
    w = weights_for(req.profile, cfg)
    w2 = shift_weight(w, D.FEASIBILITY, -0.20)
    assert w2[D.FEASIBILITY] == pytest.approx(20)
    assert sum(w2.values()) == pytest.approx(100)
    scores = {s.dimension: s.score for s in req.scores}
    assert weighted_score(w2, scores) == pytest.approx(69.87, abs=0.01)

    v = decide(req, cfg)
    assert v.verdict == VerdictLabel.GO
    assert v.stability == Stability.BORDERLINE
    assert v.sensitivity.runs == 14
    assert any(r.label.startswith("feasibility weight -20%") and r.verdict == VerdictLabel.PIVOT
               for r in v.sensitivity.flips)
    assert v.weakest_dimension == D.COMPETITION


def test_step3_competition_to_3_gives_73_5_and_stays_go_under_same_weight_change(cfg):
    improved = [3.5, 3.0, 3.0, 4.0, 3.5, 4.5]
    # make 'risk' the least-confident score so the ±1 run is the one the example implies is safe
    req = make_req(improved, conf={"demand": .8, "competition": .8, "differentiation": .8,
                                   "feasibility": .8, "risk": .6, "learning": .8})
    w = weights_for(req.profile, cfg)
    scores = {s.dimension: s.score for s in req.scores}
    assert weighted_score(w, scores) == 73.5
    assert weighted_score(shift_weight(w, D.FEASIBILITY, -0.20), scores) == pytest.approx(73.1, abs=0.05)
    v = decide(req, cfg)
    assert v.verdict == VerdictLabel.GO
    assert v.stability == Stability.STABLE
    assert v.what_would_make_go == []


def test_whatif_on_worked_example_proposes_a_stable_go(cfg):
    v = decide(make_req(WORKED), cfg)
    assert v.what_would_make_go, "a BORDERLINE GO must get suggestions"
    best = v.what_would_make_go[0]
    assert best.new_verdict == VerdictLabel.GO and best.stable
