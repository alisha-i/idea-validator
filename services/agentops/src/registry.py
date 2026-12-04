"""Prompt & rubric registry (Guide §7.2): every versioned prompt and rubric with a content hash.

A verdict records the rubric set + engine version; a change to a prompt or rubric file changes its hash here, which is
how a reviewer sees that a new version needs a new evaluation run.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def prompts(directory: Path) -> list[dict[str, Any]]:
    out = []
    for p in sorted(directory.glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        out.append(
            {
                "id": f"{d.get('name', p.stem)}@v{d.get('version', 0)}",
                "file": p.name,
                "sha": _sha(p),
                "purpose": d.get("purpose", ""),
            }
        )
    return out


def rubrics(directory: Path) -> list[dict[str, Any]]:
    out = []
    for p in sorted(directory.glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        anchors = d.get("anchors", {}) or {}
        out.append(
            {
                "id": d.get("id", p.stem),
                "dimension": d.get("dimension", p.stem),
                "version": d.get("version"),
                "file": p.name,
                "sha": _sha(p),
                "anchors": len(anchors),
                "examples": len(d.get("examples", []) or []),
            }
        )
    return out
