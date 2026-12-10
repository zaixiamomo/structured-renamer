"""内核执行阶段。

标准顺序：Parsing → Grouping → Binding → Resolving → Rendering。
"""

from sr.kernel.execution.stages.binding import BindingStage
from sr.kernel.execution.stages.grouping import GroupingStage
from sr.kernel.execution.stages.parsing import ParsingStage
from sr.kernel.execution.stages.rendering import RenderingStage
from sr.kernel.execution.stages.resolving import ResolvingStage

__all__ = [
    "BindingStage",
    "GroupingStage",
    "ParsingStage",
    "RenderingStage",
    "ResolvingStage",
]
