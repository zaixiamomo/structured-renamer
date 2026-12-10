"""需要事实决策的问题。"""

from __future__ import annotations

from enum import Enum

from sr.model.gap import Gap, aggregate_gaps, gap_key
from sr.model.gap import make_gap as _make_gap

__all__ = ["Gap", "GapCode", "aggregate_gaps", "gap_key", "make_gap"]


class GapCode(str, Enum):
    """内核内置的问题代码；插件也可以使用自己的字符串代码。"""

    MISSING = "missing"
    CONFLICT = "conflict"
    FAILED = "failed"
    SKIPPED = "skipped"
    AMBIGUOUS = "ambiguous"
    CYCLE = "cycle"
    UNBOUND = "unbound"
    INVALID = "invalid"


def make_gap(
    *,
    subject: str,
    field: str,
    code: str | GapCode,
    scope: str = "",
    reason: str = "",
    blocks: tuple[str, ...] = (),
    causes: tuple[str, ...] = (),
) -> Gap:
    """构造一个带稳定标识与因果链的缺口。"""
    resolved_code = code.value if isinstance(code, GapCode) else code
    return _make_gap(
        subject=subject,
        field=field,
        code=resolved_code,
        scope=scope,
        reason=reason,
        blocks=blocks,
        causes=causes,
    )
