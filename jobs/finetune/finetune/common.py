"""Shared helpers for the M10t pipeline: paths, loading the scorer prompt, the split rule, JSONL io.

The chat format MUST be the one the M10 scorer sends at inference time, so we import
``services/scorer/src/main.py::build_messages`` instead of re-writing it (train/serve skew is a classic bug).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import sys
from collections.abc import Iterable
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parents[1]
DATA = HERE / "data"
DIMENSIONS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
RUBRIC_SET = "r1"  # MUST equal RUBRIC_SET_VERSION (k8s/base/app-config.yaml) — the prompt text includes it
TEST_SHARE = 0.2
VAL_SHARE = 0.1  # of the training ideas, for validation loss during training


def load_module(name: str, path: Path) -> ModuleType:
    """Import a service module by file path (services are not installable packages)."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def scorer_module() -> ModuleType:
    """Loaded once per process: the module registers Prometheus metrics, which may exist only once."""
    if "scorer_src.main" in sys.modules:
        return sys.modules["scorer_src.main"]
    os.environ.setdefault("RUBRIC_DIR", str(ROOT / "rubrics"))
    pkg = ROOT / "services" / "scorer" / "src"
    # main.py does "from . import heuristic" → load it as a package
    spec = importlib.util.spec_from_file_location("scorer_src", pkg / "__init__.py", submodule_search_locations=[str(pkg)])
    if spec is None or spec.loader is None:
        raise ImportError(pkg)
    package = importlib.util.module_from_spec(spec)
    sys.modules["scorer_src"] = package
    spec.loader.exec_module(package)
    return load_module("scorer_src.main", pkg / "main.py")


def _rank_key(idea_id: str) -> str:
    return hashlib.sha256(idea_id.encode()).hexdigest()


def assign_splits(idea_ids: list[str]) -> dict[str, str]:
    """Deterministic split BY IDEA (Guide §6.1): every example of one idea lands in the same split.

    Ideas are ordered by sha256(id) (a fixed pseudo-random order, independent of file order); the first 20 %
    (rounded up) are test, the next 10 % (rounded up) are val, the rest train. Rank-based rather than a hash
    threshold so the test set is exactly 20 % — with 54 ideas a threshold gave only 9 test ideas by chance.
    """
    order = sorted(idea_ids, key=_rank_key)
    n_test = math.ceil(len(order) * TEST_SHARE)
    n_val = math.ceil(len(order) * VAL_SHARE)
    out = {}
    for i, idea_id in enumerate(order):
        out[idea_id] = "test" if i < n_test else "val" if i < n_test + n_val else "train"
    return out


def idea_hash(text: str) -> str:
    norm = " ".join(text.lower().split())
    return hashlib.sha256(norm.encode()).hexdigest()[:16]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
            n += 1
    return n


def labelled_eval_hashes() -> set[str]:
    """Hashes of ideas in eval/labelled/ (tuning set) — these must NEVER appear in training data."""
    out: set[str] = set()
    folder = ROOT / "eval" / "labelled"
    if not folder.exists():
        return out
    import yaml

    for p in folder.glob("*.y*ml"):
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        for item in doc.get("ideas", []) if isinstance(doc, dict) else []:
            text = item.get("text") or item.get("idea") or ""
            if text:
                out.add(idea_hash(text))
    return out
