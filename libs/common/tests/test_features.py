"""Rules found by the Day 5 evaluation: relevance-aware evidence counting and three missing risk blockers."""

from common.features import compute_features, risk_blockers, supporting
from contracts import StudentProfile

PROFILE = StudentProfile(user_id="u", skills=["python"], hours_per_week=10, weeks_available=10)


def ev(i: int, source: str, text: str) -> dict:
    return {"evidence_id": f"card_{i}#c0", "card_id": f"card_{i}", "source": source, "name": f"P{i}", "quote": text}


def test_off_topic_evidence_does_not_count_as_sources() -> None:
    idea = "A booking app for traditional camel races in rural Rajasthan"
    unrelated = [ev(i, "github" if i % 2 else "hackernews", "A captcha solver for developers") for i in range(8)]
    facts, feats = compute_features(idea, PROFILE, unrelated)
    assert facts.n_sources == 0 and facts.n_platforms == 0 and feats["n_retrieved"] == 8
    assert facts.missing and "key words" in facts.missing[0]


def test_on_topic_evidence_counts() -> None:
    idea = "A dashboard that shows flaky tests and GitHub Actions run times"
    related = [
        ev(1, "github", "Detect flaky tests in GitHub Actions"),
        ev(2, "hackernews", "Our flaky tests slow every PR"),
        ev(3, "github", "GitHub Actions run times dashboard"),
    ]
    assert len(supporting(idea, related)) == 3
    facts, _ = compute_features(idea, PROFILE, related)
    assert facts.n_sources == 3 and facts.n_platforms == 2


def test_new_risk_blockers() -> None:
    assert risk_blockers("A platform where users bet on the outcomes of university exams with real money")
    assert risk_blockers("A video streaming site that lets students watch the latest movies for free")
    assert risk_blockers("A mobile app that tracks students' locations so parents can see where their children are")
    assert not risk_blockers("A study timer that logs focus sessions per course")
