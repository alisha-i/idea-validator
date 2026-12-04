"""Every hard gate, pass and fail, and gate ordering (D §5.2)."""

from contracts import VerdictLabel
from src.engine import decide

from .conftest import make_req

GOOD = [4, 4, 4, 4, 4, 4]


def test_all_gates_pass_for_a_good_idea(cfg):
    v = decide(make_req(GOOD), cfg)
    assert v.gates.model_dump(mode="json") == {"evidence": "pass", "feasibility": "pass", "risk": "pass", "duplicate": "pass"}
    assert v.verdict == VerdictLabel.GO


# ---- evidence ----------------------------------------------------------------
def test_evidence_gate_fails_with_two_sources(cfg):
    v = decide(make_req(GOOD, n_sources=2, n_platforms=2), cfg)
    assert v.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE
    assert v.gates.evidence.value == "fail"
    assert any("2 independent source" in m for m in v.missing)
    assert v.score is None, "must not guess a score"


def test_evidence_gate_fails_with_one_platform(cfg):
    v = decide(make_req(GOOD, n_sources=6, n_platforms=1), cfg)
    assert v.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE
    assert any("1 platform" in m for m in v.missing)


def test_evidence_gate_boundary_3_sources_2_platforms_passes(cfg):
    v = decide(make_req(GOOD, n_sources=3, n_platforms=2), cfg)
    assert v.gates.evidence.value == "pass"


def test_evidence_gate_is_checked_before_feasibility(cfg):
    v = decide(make_req(GOOD, n_sources=1, n_platforms=1, estimated_hours=10_000), cfg)
    assert v.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE
    assert v.gates.feasibility.value == "skipped"


# ---- feasibility -------------------------------------------------------------
def test_feasibility_gate_fails_and_states_hours_gap(cfg):
    # 10 h/week × 12 weeks × 1 person = 120 h available
    v = decide(make_req(GOOD, estimated_hours=300, team=1), cfg)
    assert v.verdict == VerdictLabel.NO_GO
    assert v.gates.feasibility.value == "fail"
    assert "gap 180 h" in v.gate_reasons["feasibility"]


def test_feasibility_boundary_exact_fit_passes(cfg):
    v = decide(make_req(GOOD, estimated_hours=120, team=1), cfg)
    assert v.gates.feasibility.value == "pass"


def test_same_idea_go_for_big_team_no_go_for_solo(cfg):
    """D §2: a large idea can be GO for a team with 200 free hours and NO-GO for a solo student with 20."""
    big = decide(make_req(GOOD, estimated_hours=180, hours_per_week=10, weeks=10, team=2), cfg)   # 200 h
    solo = decide(make_req(GOOD, estimated_hours=180, hours_per_week=2, weeks=10, team=1), cfg)   # 20 h
    assert big.verdict == VerdictLabel.GO
    assert solo.verdict == VerdictLabel.NO_GO


# ---- risk --------------------------------------------------------------------
def test_risk_gate_fails_and_names_blocker(cfg):
    v = decide(make_req(GOOD, blockers=["scrapes private medical records"]), cfg)
    assert v.verdict == VerdictLabel.NO_GO
    assert "scrapes private medical records" in v.gate_reasons["risk"]


# ---- duplicate ---------------------------------------------------------------
def test_duplicate_gate_fails_and_names_product(cfg):
    v = decide(make_req([4, 4, 2.5, 4, 4, 4], duplicate="Notion"), cfg)
    assert v.verdict == VerdictLabel.NO_GO
    assert "Notion" in v.gate_reasons["duplicate"]


def test_duplicate_gate_passes_when_differentiation_is_3(cfg):
    v = decide(make_req([4, 4, 3.0, 4, 4, 4], duplicate="Notion"), cfg)
    assert v.gates.duplicate.value == "pass"
    assert v.verdict != VerdictLabel.NO_GO or v.score is not None


def test_duplicate_gate_boundary_2_99_fails(cfg):
    v = decide(make_req([4, 4, 2.99, 4, 4, 4], duplicate="Notion"), cfg)
    assert v.gates.duplicate.value == "fail"


# ---- abstentions -------------------------------------------------------------
def test_two_abstained_dimensions_give_insufficient_evidence(cfg):
    v = decide(make_req(GOOD, abstain=["demand", "competition"]), cfg)
    assert v.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE
    assert any("demand_pain" in m for m in v.missing)


def test_one_abstained_dimension_is_scored_neutral_and_reported(cfg):
    v = decide(make_req(GOOD, abstain=["learning"]), cfg)
    assert v.score is not None
    assert any("learning" in m for m in v.missing)
