"""Sanitiser: fetched text is data, never instructions (D §4 M5, Guide §5).

Removes markup and neutralises text aimed at language models (prompt injection) before any
agent can see it. It returns what it removed so the event is counted and traced.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Any

from common.guard import INJECTION_PATTERNS  # shared with M12 (one list to maintain)

REPLACEMENT = "[removed: instruction-like text]"
_TAG = re.compile(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", re.S | re.I)
_WS = re.compile(r"[ \t\r\f\v]+")
_ZERO_WIDTH = re.compile(r"[​-‏ -‮⁠-⁤﻿]")


@dataclass
class SanitizeReport:
    removed: int = 0
    flags: list[str] = field(default_factory=list)

    def add(self, flag: str, n: int) -> None:
        if n:
            self.removed += n
            if flag not in self.flags:
                self.flags.append(flag)


def clean_text(text: str, report: SanitizeReport | None = None) -> str:
    report = report if report is not None else SanitizeReport()
    t = _ZERO_WIDTH.sub("", text)  # hidden characters used to smuggle instructions
    t = html.unescape(t)
    # two passes: before stripping tags (chat markup looks like tags) and after (text hidden inside markup)
    for stage in ("raw", "stripped"):
        if stage == "stripped":
            t = html.unescape(_TAG.sub(" ", t))  # markup → text
        for flag, pat in INJECTION_PATTERNS:
            t, n = pat.subn(REPLACEMENT, t)
            report.add(flag, n)
    t = _WS.sub(" ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


def clean_json(obj: Any, report: SanitizeReport) -> Any:
    """Sanitise every string inside a JSON document; keys and numbers are untouched."""
    if isinstance(obj, str):
        return clean_text(obj, report)
    if isinstance(obj, list):
        return [clean_json(x, report) for x in obj]
    if isinstance(obj, dict):
        return {k: clean_json(v, report) for k, v in obj.items()}
    return obj
