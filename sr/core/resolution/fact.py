"""带出处的事实与来源终态。"""

from dataclasses import dataclass

from sr.model.fact import Fact

__all__ = ["Fact", "Observation", "Outcome"]


@dataclass(frozen=True, slots=True)
class Outcome:
    """一个来源对某个字段的终态。"""

    subject: str
    field: str
    status: str
    source: str
    reason: str = ""

    def __post_init__(self) -> None:
        """校验来源终态字段非空。"""
        if not self.subject or not self.field or not self.source:
            raise ValueError("来源终态的 subject、field 与 source 不能为空")
        if self.status not in {"produced", "missing", "failed", "ambiguous"}:
            raise ValueError(f"未知来源终态：{self.status}")


@dataclass(frozen=True, slots=True)
class Observation:
    """一个字段当前可观察到的事实与来源终态。"""

    facts: tuple[Fact, ...] = ()
    outcomes: tuple[Outcome, ...] = ()

    def __post_init__(self) -> None:
        """冻结事实与终态容器。"""
        object.__setattr__(self, "facts", tuple(self.facts))
        object.__setattr__(self, "outcomes", tuple(self.outcomes))
