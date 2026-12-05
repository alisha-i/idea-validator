"""Step 3 of M10t — the human check (Guide §6.1: "check at least 60 by hand and mark them").

    python -m finetune.review              # walks through every TEST example not yet checked
    python -m finetune.review --split val  # optional: check more
    python -m finetune.review --summary    # how many are checked, and how often you changed the draft

For each example it shows the idea, the profile, the computed features, the evidence and the draft label.
Press Enter to accept the draft, or type a new score (e.g. 2.5), or "a" to mark it abstained, or "s" to skip,
or "q" to stop. Each answer is saved immediately to data/human_checks.jsonl, so you can stop and resume.
Those checked examples are the test set the comparison table is computed on.
"""

from __future__ import annotations

import argparse
import json
import textwrap
from datetime import UTC, datetime
from typing import Any

from .common import DATA, read_jsonl, write_jsonl

CHECKS = DATA / "human_checks.jsonl"


def show(ex: dict[str, Any], draft: dict[str, Any]) -> None:
    p = ex["profile"]
    print("\n" + "=" * 100)
    print(f"{ex['example_id']}   [{ex['split']}]   dimension: {ex['dimension'].upper()}")
    print(textwrap.fill("IDEA: " + ex["idea"], 100))
    print(
        f"PROFILE: goal={p['goal']} team={p['team_size']} {p['hours_per_week']}h/wk × {p['weeks_available']}wk "
        f"skills={p['skills']} compute={p['compute']}"
    )
    print("FEATURES:", json.dumps(ex["features"], ensure_ascii=False))
    print("EVIDENCE:")
    for e in ex["evidence"]:
        mark = "*" if e["evidence_id"] in draft["evidence_ids"] else " "
        quote = e["quote"].replace("\n", " ")[:160]
        print(f" {mark} {e['evidence_id']:<24} {e['source'][:10]:<10} {e.get('name', '')[:28]:<28} {quote}")
    tag = "ABSTAIN" if draft["abstained"] else f"{draft['score']}  (conf {draft['confidence']})"
    print(f"DRAFT: {tag}  — {draft['reason']}")


def summary(checks: list[dict[str, Any]]) -> dict[str, Any]:
    changed = [c for c in checks if c["human"]["score"] != c["draft_score"] or c["human"]["abstained"] != c["draft_abstained"]]
    diffs = [abs(c["human"]["score"] - c["draft_score"]) for c in checks]
    return {
        "checked": len(checks),
        "changed": len(changed),
        "mean_abs_change": round(sum(diffs) / len(diffs), 3) if diffs else 0.0,
        "by_split": {s: sum(1 for c in checks if c.get("split") == s) for s in ("train", "val", "test")},
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", default="test", choices=["train", "val", "test"])
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--reviewer", default="me")
    ap.add_argument("--ids", nargs="+", help="re-check these example ids even if already checked")
    args = ap.parse_args()
    examples = {e["example_id"]: e for e in read_jsonl(DATA / "examples.jsonl")}
    drafts = {d["example_id"]: d["draft"] for d in read_jsonl(DATA / "draft_labels.jsonl")}
    checks = {c["example_id"]: c for c in read_jsonl(CHECKS)}
    if args.summary:
        print(json.dumps(summary(list(checks.values())), indent=2))
        return
    if args.ids:
        todo = [examples[i] for i in args.ids if i in examples]
    else:
        todo = [e for e in examples.values() if e["split"] == args.split and e["example_id"] not in checks]
    print(
        f"{len(todo)} examples to check in split '{args.split}'. "
        "Enter = accept, number = new score, a = abstain, s = skip, q = quit"
    )
    for ex in todo:
        draft = drafts[ex["example_id"]]
        show(ex, draft)
        ans = input("your label> ").strip().lower()
        if ans == "q":
            break
        if ans == "s":
            continue
        human = dict(draft)
        if ans == "a":
            human = {
                "score": 0.0,
                "confidence": 0.0,
                "evidence_ids": [],
                "abstained": True,
                "reason": input("why abstain> ").strip() or "not enough evidence",
            }
        elif ans:
            try:
                new = float(ans)
                assert 0 <= new <= 5 and new * 2 == int(new * 2)
            except (ValueError, AssertionError):
                print("  ! use a number 0..5 in half steps; skipped")
                continue
            human["score"] = new
            human["abstained"] = False
            if not human["evidence_ids"]:
                human["evidence_ids"] = [ex["evidence"][0]["evidence_id"]]
            why = input("short reason (Enter keeps the draft reason)> ").strip()
            if why:
                human["reason"] = why
        checks[ex["example_id"]] = {
            "example_id": ex["example_id"],
            "split": ex["split"],
            "human": human,
            "draft_score": draft["score"],
            "draft_abstained": draft["abstained"],
            "checked_by": args.reviewer,
            "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        write_jsonl(CHECKS, checks.values())
    print(json.dumps(summary(list(checks.values())), indent=2))


if __name__ == "__main__":
    main()
