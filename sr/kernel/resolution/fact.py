"""字段事实、来源终态与观察结果。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from sr.model.fact import Fact

__all__ = ["Fact", "Observation", "Outcome", "OutcomeStatus"]


class OutcomeStatus(str, Enum):
    """一个来源对字段的终态。"""

    PRODUCED = "produced"
    MISSING = "missing"
    FAILED = "failed"
    INVALID = "invalid"
    SKIPPED = "skipped"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class Outcome:
    """一个来源对一个字段的终态。"""

    subject: str
    field: str
    status: OutcomeStatus
    source: str
    reason: str = ""


@dataclass(frozen=True, slots=True)
class Observation:
    """一个字段当前可观察到的事实与来源终态。"""

    facts: tuple[Fact, ...] = ()
    outcomes: tuple[Outcome, ...] = ()
