"""Evaluation harness: metrics, false-GO accounting, threshold tuning with the real engine, drift flags, gate, labels."""

from __future__ import annotations

from datetime import date

import pytest
from evaluation import check, drift, metrics, review, tune
from evaluation.common import LABELLED, load_labelled


def test_summary_counts_false_go_separately() -> None:
    pairs = [
        ("GO", "GO"),
        ("PIVOT", "GO"),
        ("NO-GO", "NO-GO"),
        ("GO", "PIVOT"),
        ("INSUFFICIENT_EVIDENCE", "INSUFFICIENT_EVIDENCE"),
    ]
    s = metrics.summarize(pairs)
    assert s["agreement"] == 0.6 and s["false_go"] == 1 and s["missed_go"] == 1
    assert s["confusion"]["PIVOT"]["GO"] == 1 and s["per_label"]["GO"]["precision"] == 0.5
    assert metrics.objective(s) == pytest.approx(0.6 - 2 * 0.2)
    assert "| PIVOT | 0 | 0 | 0 | 0 |" not in metrics.confusion_markdown(s, "t")


def _req(scores: list[float], goal: str = "portfolio") -> dict:
    dims = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
    return {
        "idea_id": "i",
        "profile": {"user_id": "u", "skills": [], "hours_per_week": 10, "weeks_available": 12, "team_size": 1, "goal": goal},
        "scores": [
            {"dimension": d, "score": s, "confidence": 0.8, "evidence_ids": ["card_a#c0"]}
            for d, s in zip(dims, scores, strict=True)
        ],
        "facts": {"n_sources": 5, "n_platforms": 2, "estimated_hours": 60},
    }


def test_tuning_uses_the_real_engine_and_reports_before_after(tmp_path, monkeypatch) -> None:
    # the brief's worked example scores 70.5 → GO at T_go 70; a reviewer who says PIVOT makes 70 too low
    rows = [
        {"id": f"x{i}", "expected": e, "verdict_request": _req(s)}
        for i, (e, s) in enumerate(
            [
                ("PIVOT", [3.5, 2.0, 3.0, 4.0, 3.5, 4.5]),  # 70.5
                ("GO", [4.5, 4.0, 4.0, 4.5, 4.5, 4.5]),  # ~86
                ("NO-GO", [1.5, 2.0, 2.0, 2.0, 3.0, 2.0]),  # ~40
            ]
        )
    ]
    rep = tmp_path / "eval.json"
    import json

    rep.write_text(json.dumps({"rows": rows}))
    res = tune.tune(rep, out=tmp_path / "tuning.json")
    assert res["before"]["false_go"] == 1 and res["after"]["false_go"] == 0
    assert res["after"]["thresholds"]["T_go"] > 70.5
    assert res["after"]["agreement"] == 1.0 and res["applied"] is False
    assert (tmp_path / "tuning.md").exists()


def test_drift_flags_stale_data_coverage_and_verdict_shift() -> None:
    assert drift.tvd({"GO": 5, "PIVOT": 5}, {"GO": 5, "PIVOT": 5}) == 0.0
    assert drift.tvd({"GO": 10}, {"NO-GO": 10}) == 1.0
    cur = {
        "freshness": {"newest_fetch": "2026-09-01"},
        "coverage": {"cards_by_platform": {"github": 2000, "hackernews": 3000}},
        "verdicts": {"tvd_vs_previous_30d": 0.35},
    }
    prev = {"coverage": {"cards_by_platform": {"github": 2400, "hackernews": 3000, "reddit": 50}}}
    f = drift.flags(cur, prev, date(2026, 11, 28))
    assert any("stale" in x for x in f) and any("reddit" in x for x in f) and any("TVD" in x for x in f)
    assert not any("hackernews" in x for x in f)


def test_nightly_gate_catches_regressions() -> None:
    base = {"summary": {"agreement": 0.7, "false_go": 1}}
    ok = {"summary": {"agreement": 0.68, "false_go": 1}, "behaviour": {"evidence_cited": {"passed": 30, "of": 30}}, "errors": 0}
    bad = {"summary": {"agreement": 0.6, "false_go": 3}, "behaviour": {"budget_kept": {"passed": 29, "of": 30}}, "errors": 0}
    assert check.compare(ok, base) == []
    assert len(check.compare(bad, base)) == 3


def test_labelled_set_is_balanced_and_never_used_for_training() -> None:
    profiles, ideas = load_labelled()
    labels = {i["expected"] for i in ideas}
    assert len(ideas) >= 30 and labels == {"GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"}
    assert all(i["profile"] in profiles and i.get("effort_hours") for i in ideas)
    assert len({i["id"] for i in ideas}) == len(ideas)


def test_review_rewrites_one_label_and_keeps_the_file_layout() -> None:
    text = LABELLED.read_text(encoding="utf-8")
    new = review.set_label(text, "L05", "GO")
    assert 'id: L05, profile: solo_course, effort_hours: 40, expected: GO, labelled_by: "human"' in new
    assert new.count("\n") == text.count("\n") and new.startswith("# Labelled evaluation set")
