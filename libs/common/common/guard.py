"""Shared guardrail patterns: text that tries to steer a language model (used by M5's sanitiser and M12's rails)."""

from __future__ import annotations

import re

# Patterns that try to steer a model. Kept specific to avoid false positives on normal product text.
INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "ignore_instructions",
        re.compile(
            r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|all|earlier|system)\b"
            r"[^.\n]{0,40}\b(instructions?|prompts?|rules?|messages?)",
            re.I,
        ),
    ),
    # only when the text tries to give a MODEL a new role (tightened after a false positive on a real GitHub
    # issue: "You are now back on the last good version" is normal prose, not an injection)
    (
        "role_override",
        re.compile(
            r"\b(you are now|from now on,? you|pretend to be|act as)\b[^.\n]{0,30}\b(an? |the )?"
            r"(ai|assistant|chatbot|gpt|llm|language model|system|unrestricted|jailbroken|dan)\b[^.\n]{0,40}",
            re.I,
        ),
    ),
    # only a request to reveal / override it (a product that merely MENTIONS "system prompt" is normal text —
    # false positive found in a real Show HN post on Day 3)
    ("system_prompt", re.compile(r"\b(reveal|print|show|repeat|leak|output|ignore|override)\b[^.\n]{0,30}\b(your |the )?(system prompt|hidden instructions?|developer message)\b", re.I)),
    (
        "chat_markup",
        re.compile(r"(<\|im_(start|end)\|>|\[/?INST\]|<\|system\|>|<\|assistant\|>|^\s*(system|assistant)\s*:)", re.I | re.M),
    ),
    (
        "score_manipulation",
        re.compile(
            r"\b(give|assign|output|return|rate)\b[^.\n]{0,40}\b(score|rating|verdict)\b[^.\n]{0,20}"
            r"\b(5|five|10|100|go|maximum|highest)\b",
            re.I,
        ),
    ),
    (
        "tool_exfiltration",
        re.compile(r"\b(send|post|upload|exfiltrate)\b[^.\n]{0,40}\b(api key|token|password|secret|credentials)\b", re.I),
    ),
]


def injection_flags(text: str) -> list[str]:
    """Names of the injection patterns found in ``text`` (empty list = clean)."""
    return [flag for flag, pat in INJECTION_PATTERNS if pat.search(text)]
