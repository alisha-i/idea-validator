"""Property-based tests: determinism, monotonicity and invariants hold for *any* valid input."""

from hypothesis import given, settings
from hypothesis import strategies as st

from contracts import Dimension, Goal, VerdictLabel
from src.engine import decide, get_config, shift_weight, weighted_score, weights_for

from .conftest import make_req

CFG = get_config()
score = st.floats(min_value=0, max_value=5, allow_nan=False).map(lambda x: round(x * 2) / 2)
scores6 = st.lists(score, min_size=6, max_size=6)
goals = st.sampled_from(list(Goal))
RANK = {VerdictLabel.NO_GO: 0, VerdictLabel.PIVOT: 1, VerdictLabel.GO: 2}


@settings(max_examples=40, deadline=None)
@given(scores6, goals)
def test_deterministic(s, g):
    a = decide(make_req(s, goal=g), CFG)
    b = decide(make_req(s, goal=g), CFG)
    assert a.model_dump(exclude={"scores"}) == b.model_dump(exclude={"scores"})


@settings(max_examples=150, deadline=None)
@given(scores6, goals, st.integers(min_value=0, max_value=5))
def test_raising_a_score_never_lowers_the_score_or_verdict(s, g, i):
    if s[i] >= 5:
        return
    better = list(s)
    better[i] = min(5, s[i] + 0.5)
    a = decide(make_req(s, goal=g), CFG, with_whatif=False)
    b = decide(make_req(better, goal=g), CFG, with_whatif=False)
    assert b.score >= a.score
    assert RANK[b.verdict] >= RANK[a.verdict]


@settings(max_examples=150, deadline=None)
@given(scores6, goals)
def test_score_in_range(s, g):
    v = decide(make_req(s, goal=g), CFG, with_whatif=False)
    assert 0 <= v.score <= 100


@settings(max_examples=100, deadline=None)
@given(goals, st.sampled_from(list(Dimension)), st.floats(min_value=-0.5, max_value=0.5))
def test_weight_shift_preserves_total(g, d, f):
    w = weights_for(make_req([1] * 6, goal=g).profile, CFG)
    assert abs(sum(shift_weight(w, d, f).values()) - 100) < 1e-9


@settings(max_examples=100, deadline=None)
@given(st.floats(min_value=0, max_value=5, allow_nan=False), goals)
def test_uniform_scores_give_20x(u, g):
    w = weights_for(make_req([1] * 6, goal=g).profile, CFG)
    assert abs(weighted_score(w, {d: u for d in Dimension}) - 20 * u) < 1e-3
