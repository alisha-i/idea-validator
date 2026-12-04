#!/usr/bin/env python3
"""How much of the brief is covered? Reads docs/REQUIREMENTS_TRACEABILITY.md and prints coverage per section.

Scoring: ✅ done = 1, 🟡 partial = 0.5, 👤 built but waiting for a manual step by me = 0.5, ⬜ not started = 0.

    python scripts/coverage_report.py            # print
    python scripts/coverage_report.py --write    # also refresh the coverage block at the top of the matrix
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "docs" / "REQUIREMENTS_TRACEABILITY.md"
WEIGHT = {"✅": 1.0, "🟡": 0.5, "👤": 0.5, "⬜": 0.0}
START, END = "<!-- coverage:start -->", "<!-- coverage:end -->"


def parse(text: str) -> dict[str, list[tuple[str, str]]]:
    sections: dict[str, list[tuple[str, str]]] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        m = re.match(r"\| (\S+) \|.*\| (✅|🟡|👤|⬜) \|\s*$", line)
        if m and current:
            sections[current].append((m.group(1), m.group(2)))
    return {k: v for k, v in sections.items() if v}


def report(sections: dict[str, list[tuple[str, str]]]) -> str:
    rows, total, n = [], 0.0, 0
    counts = {k: 0 for k in WEIGHT}
    for name, items in sections.items():
        score = sum(WEIGHT[s] for _, s in items)
        total += score
        n += len(items)
        for _, s in items:
            counts[s] += 1
        rows.append(f"| {name} | {len(items)} | {sum(1 for _, s in items if s == '✅')} | {score / len(items):.0%} |")
    lines = [
        f"**Overall coverage: {total / n:.0%}** of {n} tracked requirements "
        f"(✅ {counts['✅']} · 🟡 {counts['🟡']} · 👤 {counts['👤']} · ⬜ {counts['⬜']}).",
        "",
        "| Section | Items | Done | Coverage |",
        "|---|---|---|---|",
        *rows,
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    text = DOC.read_text(encoding="utf-8")
    out = report(parse(text))
    print(out)
    if "--write" in sys.argv:
        block = f"{START}\n{out}\n{END}"
        if START in text:
            text = re.sub(re.escape(START) + r".*?" + re.escape(END), block, text, flags=re.S)
        else:
            text = text.replace("\n## A.", f"\n{block}\n\n## A.", 1)
        DOC.write_text(text, encoding="utf-8")
