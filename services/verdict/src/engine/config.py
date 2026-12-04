"""Engine configuration loaded from YAML (mounted as a Kubernetes ConfigMap)."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator

from contracts import DIMENSION_ORDER, Goal


def _repo_root(levels: int) -> Path:
    """Repo root when running from a checkout; "/" inside the slim images, where the Dockerfile copies config,
    rubrics and prompts to /config, /rubrics and /prompts (/app/src/main.py has too few parents — Day 3b crash)."""
    parents = Path(__file__).resolve().parents
    return parents[levels] if len(parents) > levels else Path("/")


class ThresholdCfg(BaseModel):
    T_go: float = 70.0
    T_no: float = 50.0
    floor: float = 1.5

    @model_validator(mode="after")
    def _ordered(self) -> ThresholdCfg:
        if not self.T_no <= self.T_go:
            raise ValueError("T_no must be <= T_go")
        return self


class ConfidenceCfg(BaseModel):
    min_overall: float = 0.5
    mean_weight: float = 0.7
    sources_weight: float = 0.3
    sources_for_full: int = 5


class GateCfg(BaseModel):
    evidence_min_sources: int = 3
    evidence_min_platforms: int = 2
    duplicate_differentiation_override: float = 3.0
    max_abstained_dimensions: int = 1
    abstained_neutral_score: float = 2.5


class ChallengeCfg(BaseModel):
    score_penalty: float = 0.5
    max_score_penalty: float = 1.0
    confidence_penalty: float = 0.1


class SensitivityCfg(BaseModel):
    weight_delta: float = 0.20
    score_delta: float = 1.0


class WhatIfCfg(BaseModel):
    step: float = 0.5
    max_suggestions: int = 3
    try_pairs: bool = True


class EngineConfig(BaseModel):
    engine_version: str = "m11@v1"
    weights_version: str = "w1"
    rubric_set_version: str = "r1"
    weights: dict[Goal, dict[str, float]]
    thresholds: ThresholdCfg = Field(default_factory=ThresholdCfg)
    confidence: ConfidenceCfg = Field(default_factory=ConfidenceCfg)
    gates: GateCfg = Field(default_factory=GateCfg)
    challenge: ChallengeCfg = Field(default_factory=ChallengeCfg)
    sensitivity: SensitivityCfg = Field(default_factory=SensitivityCfg)
    whatif: WhatIfCfg = Field(default_factory=WhatIfCfg)
    hints: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _weights_valid(self) -> EngineConfig:
        expected = {d.value for d in DIMENSION_ORDER}
        for goal in Goal:
            if goal not in self.weights:
                raise ValueError(f"missing weight preset for goal {goal.value}")
            row = self.weights[goal]
            if set(row) != expected:
                raise ValueError(f"weights for {goal.value} must cover exactly {sorted(expected)}")
            if abs(sum(row.values()) - 100) > 1e-6:
                raise ValueError(f"weights for {goal.value} must sum to 100, got {sum(row.values())}")
            if any(w < 0 for w in row.values()):
                raise ValueError("weights must be non-negative")
        return self


DEFAULT_CONFIG_PATH = _repo_root(4) / "config" / "verdict.yaml"


def load_config(path: str | Path | None = None) -> EngineConfig:
    p = Path(path) if path else Path(os.environ.get("VERDICT_CONFIG", str(DEFAULT_CONFIG_PATH)))
    with p.open(encoding="utf-8") as fh:
        return EngineConfig.model_validate(yaml.safe_load(fh))


@lru_cache(maxsize=1)
def get_config() -> EngineConfig:
    return load_config()
