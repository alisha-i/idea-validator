"""Confirm or correct the labelled verdicts by hand (they start as AI drafts: labelled_by "draft:claude").

    python -m evaluation review

Shows each draft (idea, profile, the reviewer's hour estimate, expected verdict, why). Enter = agree;
g / p / n / i = change to GO / PIVOT / NO-GO / INSUFFICIENT_EVIDENCE; s = skip; q = stop. Saved after every answer.
"""

from __future__ import annotations

import re
from pathlib import Path

from .common import LABELLED, load_labelled

KEYS = {"g": "GO", "p": "PIVOT", "n": "NO-GO", "i": "INSUFFICIENT_EVIDENCE"}


def set_label(text: str, idea_id: str, expected: str) -> str:
    """Rewrite one idea's line in place (keeps comments and layout of the YAML file)."""
    pat = re.compile(rf"^(- \{{id: {re.escape(idea_id)},.*?expected: )([A-Z_-]+)(, labelled_by: )\"[^\"]*\"", re.M)
    new, n = pat.subn(rf'\g<1>{expected}\g<3>"human"', text)
    if n != 1:
        raise ValueError(f"idea {idea_id} not found exactly once")
    return new


def review(path: Path = LABELLED) -> None:
    profiles, ideas = load_labelled(path)
    todo = [i for i in ideas if i.get("labelled_by", "human") != "human"]
    print(f"{len(todo)} draft labels to confirm. Enter = agree · g/p/n/i = change · s = skip · q = quit")
    for item in todo:
        p = profiles[item["profile"]]
        hours = p["hours_per_week"] * p["weeks_available"] * p["team_size"]
        print("\n" + "=" * 90)
        print(f"{item['id']}  {item['text']}")
        print(f"profile {item['profile']}: goal {p['goal']}, {hours} h available, skills {p['skills']}")
        print(f"reviewer estimate {item.get('effort_hours')} h · DRAFT: {item['expected']} — {item.get('why', '')}")
        ans = input("your verdict> ").strip().lower()
        if ans == "q":
            break
        if ans == "s":
            continue
        label = KEYS.get(ans, item["expected"]) if ans else item["expected"]
        path.write_text(set_label(path.read_text(encoding="utf-8"), item["id"], label), encoding="utf-8")
    left = sum(1 for i in load_labelled(path)[1] if i.get("labelled_by", "human") != "human")
    print(f"\n{left} draft label(s) left.")
