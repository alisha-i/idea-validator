"""Weighted score, presets, thresholds, floor and confidence (D §5.3)."""

import pytest

from contracts import Dimension, Goal, VerdictLabel
from src.engine import decide, load_config, overall_confidence, weighted_score, weights_for
from src.engine.config import DEFAULT_CONFIG_PATH

from .conftest import make_req

D = Dimension


@pytest.mark.parametrize("goal", list(Goal))
def test_presets_sum_to_100(cfg, goal):
    assert sum(cfg.weights[goal].values()) == 100


def test_presets_match_the_description(cfg):
    assert cfg.weights[Goal.STARTUP] == {"demand_pain": 25, "competition": 20, "differentiation": 20,
                                          "feasibility": 15, "risk": 15, "learning": 5}
    assert cfg.weights[Goal.COURSE_PROJECT]["feasibility"] == 35


def test_starting_thresholds(cfg):
    assert (cfg.thresholds.T_go, cfg.thresholds.T_no, cfg.thresholds.floor) == (70, 50, 1.5)


def test_all_fives_is_100_and_all_zeros_is_0(cfg):
    w = weights_for(make_req([0] * 6).profile, cfg)
    assert weighted_score(w, {d: 5 for d in D}) == 100
    assert weighted_score(w, {d: 0 for d in D}) == 0


def _uniform_for_score(target: float) -> list[float]:
    s = target / 20  # uniform score s ⇒ weighted score 20·s
    return [s] * 6


@pytest.mark.parametrize("target,expected", [
    (70.0, VerdictLabel.GO), (69.99, VerdictLabel.PIVOT),
    (50.0, VerdictLabel.PIVOT), (49.99, VerdictLabel.NO_GO),
])
def test_threshold_edges(cfg, target, expected):
    v = decide(make_req(_uniform_for_score(target)), cfg)
    assert v.score == pytest.approx(target, abs=1e-6)
    assert v.verdict == expected


def test_floor_breach_turns_high_score_into_pivot_and_names_it(cfg):
    # risk 1.4 < floor 1.5, overall score still ≥ 70
    v = decide(make_req([5, 5, 5, 5, 1.4, 5]), cfg)
    assert v.score >= 70
    assert v.verdict == VerdictLabel.PIVOT
    assert v.weakest_dimension == D.RISK
    assert "floor" in v.reason


def test_floor_exactly_1_5_is_not_a_breach(cfg):
    v = decide(make_req([5, 5, 5, 5, 1.5, 5]), cfg)
    assert v.verdict == VerdictLabel.GO


def test_learning_is_not_subject_to_the_floor(cfg):
    v = decide(make_req([5, 5, 5, 5, 5, 0.5], goal=Goal.STARTUP), cfg)
    assert v.verdict == VerdictLabel.GO


def test_confidence_formula(cfg):
    confs = {d: 0.6 for d in D}
    assert overall_confidence(confs, 5, cfg) == pytest.approx(0.7 * 0.6 + 0.3)
    assert overall_confidence(confs, 10, cfg) == pytest.approx(0.72)  # sources capped at 1
    assert overall_confidence(confs, 3, cfg) == pytest.approx(0.42 + 0.3 * 0.6)


def test_confidence_just_below_half_abstains(cfg):
    # 0.7·c + 0.3·(3/5) = 0.49  →  c = 0.4429
    v = decide(make_req([4] * 6, conf=0.4429, n_sources=3), cfg)
    assert v.confidence < 0.5
    assert v.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE
    assert any("confidence" in m for m in v.missing)


def test_confidence_exactly_half_scores(cfg):
    # 0.7·c + 0.18 = 0.5 → c = 0.457142857…
    v = decide(make_req([4] * 6, conf=0.32 / 0.7, n_sources=3), cfg)
    assert v.confidence == pytest.approx(0.5)
    assert v.verdict == VerdictLabel.GO


def test_goal_changes_the_verdict(cfg):
    scores = [2.0, 2.0, 2.5, 5.0, 4.0, 5.0]  # very feasible, weak market
    course = decide(make_req(scores, goal=Goal.COURSE_PROJECT), cfg)
    startup = decide(make_req(scores, goal=Goal.STARTUP), cfg)
    assert course.score > startup.score
    assert course.verdict != startup.verdict


def test_versions_recorded(cfg):
    v = decide(make_req([4] * 6), cfg)
    assert v.versions == {"engine": "m11@v1", "rubrics": "r1", "profile_weights": "w1"}


def test_bad_config_rejected(tmp_path):
    bad = DEFAULT_CONFIG_PATH.read_text().replace("learning: 5 }", "learning: 6 }", 1)
    p = tmp_path / "bad.yaml"
    p.write_text(bad)
    with pytest.raises(ValueError, match="sum to 100"):
        load_config(p)
