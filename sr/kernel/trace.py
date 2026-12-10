"""自动接线的可解释轨迹。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class TraceKind(str, Enum):
    """轨迹事件类型。"""

    DEMAND = "demand"
    PRODUCER = "producer"
    SKIP = "skip"
    VALIDATION = "validation"
    DECISION = "decision"
    GAP = "gap"


@dataclass(frozen=True, slots=True)
class TraceEvent:
    """一条可解释事件。"""

    kind: TraceKind
    field: str = ""
    plugin: str = ""
    reason: str = ""
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Trace:
    """一次规则或文件求值的完整轨迹。

    自动接线必须可解释：某个字段为什么来自这个插件、其他候选为什么
    被跳过、缺口是如何沿依赖链传播的，都要能从轨迹里看出来。
    """

    events: tuple[TraceEvent, ...] = ()

    def record(self, event: TraceEvent) -> Trace:
        """追加一条事件并返回新轨迹。"""
        return Trace((*self.events, event))

    def extend(self, events: tuple[TraceEvent, ...]) -> Trace:
        """追加一批事件并返回新轨迹。"""
        return Trace((*self.events, *events))
