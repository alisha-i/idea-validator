"""Shared enumerations used by every module.

Kept as ``str`` enums so they serialise to plain JSON strings.
"""

from enum import Enum


class Dimension(str, Enum):
    DEMAND_PAIN = "demand_pain"
    COMPETITION = "competition"
    DIFFERENTIATION = "differentiation"
    FEASIBILITY = "feasibility"
    RISK = "risk"
    LEARNING = "learning"


# Order matters: the floor rule applies to the first five dimensions only (D §5.3).
DIMENSION_ORDER: tuple[Dimension, ...] = (
    Dimension.DEMAND_PAIN,
    Dimension.COMPETITION,
    Dimension.DIFFERENTIATION,
    Dimension.FEASIBILITY,
    Dimension.RISK,
    Dimension.LEARNING,
)
FLOOR_DIMENSIONS: tuple[Dimension, ...] = DIMENSION_ORDER[:5]


class Goal(str, Enum):
    STARTUP = "startup"
    PORTFOLIO = "portfolio"
    COURSE_PROJECT = "course_project"


class Compute(str, Enum):
    LAPTOP = "laptop"
    FREE_GPU = "free_gpu"
    PAID = "paid"


class VerdictLabel(str, Enum):
    GO = "GO"
    PIVOT = "PIVOT"
    NO_GO = "NO-GO"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class Stability(str, Enum):
    STABLE = "STABLE"
    BORDERLINE = "BORDERLINE"


class GateStatus(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    SKIPPED = "skipped"


class TraceKind(str, Enum):
    TOOL_CALL = "tool_call"
    LLM_CALL = "llm_call"
    DECISION = "decision"


class RunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    WAITING_ANSWER = "waiting_answer"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class RunKind(str, Enum):
    DISCOVER = "discover"
    VALIDATE = "validate"
