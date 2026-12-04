"""Paths and loaders shared by the evaluation commands."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml


def _root() -> Path:
    here = Path(__file__).resolve()
    for p in here.parents:  # repo checkout: the folder that holds eval/labelled; image: /app with the same layout
        if (p / "eval" / "labelled").exists():
            return p
    return Path(os.environ.get("REPO_ROOT", "/app"))


ROOT = _root()
LABELLED = ROOT / "eval" / "labelled" / "ideas.yaml"
RESULTS = ROOT / "eval" / "results"
BASELINE = ROOT / "eval" / "baseline_eval.json"


def load_labelled(path: Path = LABELLED) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    return doc["profiles"], doc["ideas"]


def load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def verdict_engine() -> ModuleType:
    """The M11 engine package itself (services/verdict/src/engine) — tuning uses the real rules, not a copy."""
    if "verdict_src.engine" in sys.modules:
        return sys.modules["verdict_src.engine"]
    pkg = ROOT / "services" / "verdict" / "src"
    spec = importlib.util.spec_from_file_location("verdict_src", pkg / "__init__.py", submodule_search_locations=[str(pkg)])
    if spec is None or spec.loader is None:
        raise ImportError(pkg)
    sys.modules["verdict_src"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sys.modules["verdict_src"])
    eng_dir = pkg / "engine"
    espec = importlib.util.spec_from_file_location(
        "verdict_src.engine", eng_dir / "__init__.py", submodule_search_locations=[str(eng_dir)]
    )
    if espec is None or espec.loader is None:
        raise ImportError(eng_dir)
    eng = importlib.util.module_from_spec(espec)
    sys.modules["verdict_src.engine"] = eng
    espec.loader.exec_module(eng)
    return eng


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))
