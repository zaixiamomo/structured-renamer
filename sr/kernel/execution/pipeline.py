"""按阶段顺序执行内核管线。

标准顺序：Parsing → Grouping → Binding → Resolving → Rendering。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from sr.kernel.execution.context import ExecutionContext


class Stage(ABC):
    """管线阶段契约。"""

    @abstractmethod
    def process(self, context: ExecutionContext) -> None:
        """处理当前执行上下文，并原地写入本阶段结果。"""
        ...


@dataclass(frozen=True, slots=True)
class Pipeline:
    """按声明顺序运行阶段。"""

    stages: tuple[Stage, ...]

    def run(self, context: ExecutionContext) -> None:
        """依次运行全部阶段。

        阶段数量与顺序由装配方固定；这里不包含条件跳转或并行逻辑。
        """
        for stage in self.stages:
            stage.process(context)
