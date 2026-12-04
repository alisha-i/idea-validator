"""M11 Verdict Engine — deterministic rules, no language model."""

from .config import EngineConfig, get_config, load_config
from .core import (
    apply_challenges,
    check_gates,
    classify,
    decide,
    overall_confidence,
    sensitivity,
    shift_weight,
    weighted_score,
    weights_for,
)
from .whatif import apply_change, what_would_make_go

__all__ = [
    "EngineConfig", "get_config", "load_config", "apply_challenges", "check_gates", "classify",
    "decide", "overall_confidence", "sensitivity", "shift_weight", "weighted_score", "weights_for",
    "what_would_make_go", "apply_change",
]
