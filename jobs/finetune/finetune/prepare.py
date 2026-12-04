"""Step 4 of M10t — final labels + chat-format JSONL for training (Guide §6.1).

    python -m finetune.prepare

final label = the human label if the example was checked by hand, otherwise the draft label.
Writes data/sft/{train,val,test}.jsonl in chat format:
    system    = the scorer's system prompt (rubric version + rubric + "JSON only")
    user      = IDEA + PROFILE + FEATURES + EVIDENCE with ids
    assistant = the score JSON
and data/dataset_card.json with counts, score coverage and the hand-check status.
The test file contains only hand-checked examples; the build fails if there are fewer than 60
(unless --allow-unchecked, which is for trying the notebook before the hand check is finished).
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from .common import DATA, DIMENSIONS, read_jsonl, scorer_module, write_jsonl

MIN_CHECKED = 60


def target_json(label: dict[str, Any]) -> str:
    """The assistant turn — exactly the JSON shape the scorer's system prompt asks for."""
    if label["abstained"]:
        obj: dict[str, Any] = {"abstained": True, "score": 0, "confidence": 0, "evidence_ids": [], "reason": label["reason"]}
    else:
        obj = {
            "score": label["score"],
            "confidence": label["confidence"],
            "evidence_ids": label["evidence_ids"],
            "reason": label["reason"],
        }
    return json.dumps(obj, ensure_ascii=False)


def chat_row(ex: dict[str, Any], label: dict[str, Any], scorer: Any, source: str) -> dict[str, Any]:
    req = scorer.ScoreIn(**{k: ex[k] for k in ("dimension", "rubric_version", "idea", "profile", "evidence", "features")})
    msgs = scorer.build_messages(req) + [{"role": "assistant", "content": target_json(label)}]
    return {
        "example_id": ex["example_id"],
        "idea_id": ex["idea_id"],
        "dimension": ex["dimension"],
        "label_source": source,
        "messages": msgs,
    }


def prepare(allow_unchecked: bool = False, out_dir: Path | None = None) -> dict[str, Any]:
    out_dir = out_dir or DATA / "sft"
    scorer = scorer_module()
    examples = read_jsonl(DATA / "examples.jsonl")
    drafts = {d["example_id"]: d for d in read_jsonl(DATA / "draft_labels.jsonl")}
    checks = {c["example_id"]: c for c in read_jsonl(DATA / "human_checks.jsonl")}
    rows: dict[str, list[dict[str, Any]]] = {"train": [], "val": [], "test": []}
    final: list[dict[str, Any]] = []
    for ex in examples:
        if ex["example_id"] in checks:
            label, source = checks[ex["example_id"]]["human"], "human"
        elif ex["example_id"] in drafts:
            label, source = drafts[ex["example_id"]]["draft"], "draft"
        else:
            continue
        if ex["split"] == "test" and source != "human" and not allow_unchecked:
            continue  # the test set is hand-checked only
        rows[ex["split"]].append(chat_row(ex, label, scorer, source))
        final.append(
            {
                "example_id": ex["example_id"],
                "split": ex["split"],
                "dimension": ex["dimension"],
                "score": label["score"],
                "abstained": label["abstained"],
                "source": source,
            }
        )
    n_checked = sum(1 for r in rows["test"] if r["label_source"] == "human")
    if n_checked < MIN_CHECKED and not allow_unchecked:
        raise SystemExit(
            f"only {n_checked} hand-checked test examples (need ≥ {MIN_CHECKED}). "
            "Run: python -m finetune.review   (or --allow-unchecked to try the notebook first)"
        )
    train_ideas = {r["idea_id"] for r in rows["train"] + rows["val"]}
    test_ideas = {r["idea_id"] for r in rows["test"]}
    if train_ideas & test_ideas:
        raise SystemExit(f"ideas in both train and test: {sorted(train_ideas & test_ideas)}")
    for split, items in rows.items():
        write_jsonl(out_dir / f"{split}.jsonl", items)
    coverage = {
        d: dict(sorted(Counter(f["score"] for f in final if f["dimension"] == d and not f["abstained"]).items()))
        for d in DIMENSIONS
    }
    card = {
        "examples": len(final),
        "splits": {s: len(v) for s, v in rows.items()},
        "ideas": {"train+val": len(train_ideas), "test": len(test_ideas)},
        "hand_checked": len(checks),
        "hand_checked_in_test": n_checked,
        "abstained": sum(1 for f in final if f["abstained"]),
        "score_levels_present": sorted({f["score"] for f in final}),
        "coverage_by_dimension": coverage,
        "label_sources": dict(Counter(f["source"] for f in final)),
        "draft_model": next(iter(drafts.values()))["draft_model"] if drafts else None,
        "split_rule": "by idea, sha256 rank: 20% test / 10% val / 70% train",
    }
    (DATA / "dataset_card.json").write_text(json.dumps(card, indent=2, default=str) + "\n", encoding="utf-8")
    return card


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--allow-unchecked", action="store_true")
    args = ap.parse_args()
    print(json.dumps(prepare(args.allow_unchecked), indent=2, default=str))


if __name__ == "__main__":
    main()
