"""M10t pipeline tests — the dataset rules from Guide §6.1 are checked on the committed data, not just on toys."""

from __future__ import annotations

import json
from collections import Counter

import pytest
import yaml
from finetune import evaluate, label_draft, prepare
from finetune.common import DATA, DIMENSIONS, ROOT, RUBRIC_SET, assign_splits, read_jsonl, scorer_module

EXAMPLES = read_jsonl(DATA / "examples.jsonl")
DRAFTS = {d["example_id"]: d["draft"] for d in read_jsonl(DATA / "draft_labels.jsonl")}


def test_at_least_300_examples_covering_all_dimensions_and_levels() -> None:
    assert len(EXAMPLES) >= 300
    assert {e["dimension"] for e in EXAMPLES} == set(DIMENSIONS)
    levels = {int(d["score"]) for d in DRAFTS.values()}
    assert levels == {0, 1, 2, 3, 4, 5}


def test_split_is_by_idea_and_deterministic() -> None:
    by_idea: dict[str, set[str]] = {}
    for e in EXAMPLES:
        by_idea.setdefault(e["idea_id"], set()).add(e["split"])
    assert all(len(s) == 1 for s in by_idea.values()), "an idea has examples in two splits"
    ids = sorted(by_idea)
    assert assign_splits(ids) == assign_splits(list(reversed(ids)))  # order of the file does not matter
    counts = Counter(assign_splits(ids).values())
    assert counts["test"] == 11 and counts["val"] == 6  # ceil(20 %) and ceil(10 %) of 54 ideas
    assert sum(1 for e in EXAMPLES if e["split"] == "test") >= 60  # room for >= 60 hand-checked labels


def test_rubric_version_in_prompts_matches_the_running_system() -> None:
    cfg = yaml.safe_load((ROOT / "k8s" / "base" / "app-config.yaml").read_text(encoding="utf-8"))
    assert cfg["data"]["RUBRIC_SET_VERSION"] == RUBRIC_SET
    assert all(e["rubric_version"] == f"{e['dimension']}@{RUBRIC_SET}" for e in EXAMPLES)


def test_every_draft_label_obeys_the_evidence_rule() -> None:
    for e in EXAMPLES:
        lab = DRAFTS[e["example_id"]]
        label_draft.validate_label(e, lab)  # raises on any violation
        valid = {x["evidence_id"] for x in e["evidence"]}
        assert set(lab["evidence_ids"]) <= valid


@pytest.mark.parametrize(
    "bad",
    [
        {"score": 3.3, "confidence": 0.5, "evidence_ids": ["X"], "reason": "r"},
        {"score": 3, "confidence": 0.5, "evidence_ids": [], "reason": "r"},
        {"score": 3, "confidence": 0.5, "evidence_ids": ["card_nope#c0"], "reason": "r"},
        {"score": 2, "confidence": 0.5, "evidence_ids": [], "reason": "r", "abstained": True},
    ],
)
def test_validate_label_rejects_bad_labels(bad: dict) -> None:
    ex = EXAMPLES[0]
    if bad["evidence_ids"] == ["X"]:
        bad["evidence_ids"] = [ex["evidence"][0]["evidence_id"]]
    with pytest.raises(label_draft.LabelError):
        label_draft.validate_label(ex, bad)


def test_training_prompt_is_byte_identical_to_the_scorer_prompt(tmp_path) -> None:
    """Train/serve skew guard: the system+user turns are produced by services/scorer build_messages."""
    scorer = scorer_module()
    prepare.prepare(allow_unchecked=True, out_dir=tmp_path)
    row = json.loads((tmp_path / "train.jsonl").read_text(encoding="utf-8").splitlines()[0])
    ex = next(e for e in EXAMPLES if e["example_id"] == row["example_id"])
    req = scorer.ScoreIn(**{k: ex[k] for k in ("dimension", "rubric_version", "idea", "profile", "evidence", "features")})
    assert row["messages"][:2] == scorer.build_messages(req)
    target = json.loads(row["messages"][2]["content"])
    assert scorer.parse_and_validate(json.dumps(target), req, "t") is not None


def test_prepare_refuses_a_test_set_without_hand_checks(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(prepare, "read_jsonl", lambda p: [] if p.name == "human_checks.jsonl" else read_jsonl(p))
    with pytest.raises(SystemExit, match="hand-checked"):
        prepare.prepare(allow_unchecked=False, out_dir=tmp_path)


def test_judge_scores_raw_outputs_like_the_scorer() -> None:
    scorer = scorer_module()
    ex = EXAMPLES[0]
    good = json.dumps({"score": 3, "confidence": 0.6, "evidence_ids": [ex["evidence"][0]["evidence_id"]], "reason": "x"})
    assert evaluate.judge(good, ex, scorer)["schema_valid"]
    fake_id = json.dumps({"score": 3, "confidence": 0.6, "evidence_ids": ["card_fake#c9"], "reason": "x"})
    j = evaluate.judge(fake_id, ex, scorer)
    assert j["valid_json"] and not j["real_ids"] and not j["schema_valid"]
    assert not evaluate.judge("sure! the score is high", ex, scorer)["valid_json"]


def test_metrics_mae_and_within_one() -> None:
    rows = [
        {
            "schema_valid": True,
            "abstained": False,
            "gold_abstained": False,
            "score": 3.0,
            "gold": 4.0,
            "valid_json": True,
            "real_ids": True,
        },
        {
            "schema_valid": True,
            "abstained": False,
            "gold_abstained": False,
            "score": 1.0,
            "gold": 4.0,
            "valid_json": True,
            "real_ids": True,
        },
        {
            "schema_valid": False,
            "abstained": None,
            "gold_abstained": False,
            "score": None,
            "gold": 2.0,
            "valid_json": False,
            "real_ids": False,
        },
    ]
    m = evaluate.metrics(rows)
    assert m["mae"] == 2.0 and m["within_1"] == 0.5 and m["valid_json"] == round(2 / 3, 3)
