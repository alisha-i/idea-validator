"""Write the two human review sheets as CSV (open them in Excel):

  eval/review/finetune_review_sheet.csv      - the 66 hand-checked fine-tuning test labels
                                               (Guide 6.1: "mark which ones were checked")
  eval/review/labelled_set_review_sheet.csv  - the 30 labelled verdicts (Guide 10: "note who labelled what")

    python scripts/export_review_sheets.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "eval" / "review"


def finetune_sheet() -> int:
    text = (ROOT / "jobs/finetune/data/human_checks.jsonl").read_text(encoding="utf-8")
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    with open(OUT / "finetune_review_sheet.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["example_id", "idea", "dimension", "split", "draft_score (teacher)", "human_score", "changed",
                    "human_confidence", "abstained", "evidence_ids", "reason", "checked_by", "checked_at"])
        for r in rows:
            h = r["human"]
            idea, dim = r["example_id"].split(":", 1)
            differs = h.get("score") != r.get("draft_score") or h.get("abstained") != r.get("draft_abstained")
            changed = "yes" if differs else "no"
            w.writerow([r["example_id"], idea, dim, r.get("split", ""), r.get("draft_score"), h.get("score"), changed,
                        h.get("confidence"), h.get("abstained"), " ".join(h.get("evidence_ids", [])), h.get("reason", ""),
                        r.get("checked_by", ""), r.get("checked_at", "")])
    return len(rows)


def labelled_sheet() -> int:
    data = yaml.safe_load((ROOT / "eval/labelled/ideas.yaml").read_text(encoding="utf-8"))
    ideas = data["ideas"]
    with open(OUT / "labelled_set_review_sheet.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "profile", "effort_hours", "expected_verdict", "labelled_by", "reviewer", "idea", "why"])
        for i in ideas:
            w.writerow([i["id"], i["profile"], i.get("effort_hours", ""), i["expected"], i.get("labelled_by", ""),
                        i.get("reviewer", ""), i["text"], i.get("why", "")])
    return len(ideas)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"finetune_review_sheet.csv: {finetune_sheet()} rows")
    print(f"labelled_set_review_sheet.csv: {labelled_sheet()} rows")
