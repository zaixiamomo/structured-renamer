"""跨层共享的不可变词汇。

本包不依赖任何其他 sr 包；只放被两个以上层同时使用的值对象与纯函数。
"""

from sr.model.delimiters import Delimiters
from sr.model.evaluation import (
    Blocked,
    Evaluation,
    Failed,
    Produced,
    Skipped,
    Unmatched,
)
from sr.model.fact import Fact
from sr.model.gap import Gap, aggregate_gaps, gap_key, make_gap

__all__ = [
    "Blocked",
    "Delimiters",
    "Evaluation",
    "Fact",
    "Failed",
    "Gap",
    "Produced",
    "Skipped",
    "Unmatched",
    "aggregate_gaps",
    "gap_key",
    "make_gap",
]
