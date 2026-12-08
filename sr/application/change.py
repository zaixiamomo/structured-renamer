"""逐文件改动、身份快照与路径约束。"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from sr.application.errors import StoredError
from sr.core.resolution.gap import Gap
from sr.core.runtime.errors import UnmatchedError

if TYPE_CHECKING:
    from sr.application.batch import Direction


@dataclass(frozen=True)
class FileStamp:
    """文件与父目录身份、大小和修改时间的快照。"""

    parent: tuple[int, int]
    file: tuple[int, int]
    size: int
    modified_ns: int

    def __post_init__(self) -> None:
        """把身份信息规范为元组。"""
        object.__setattr__(self, "parent", tuple(self.parent))
        object.__setattr__(self, "file", tuple(self.file))


@dataclass(frozen=True)
class Change:
    """单个文件的计划、临时路径、执行状态与错误。"""

    source: Path
    target: Path | None
    temporary: Path | None
    stamp: FileStamp | None
    error: Exception | None = None
    gaps: tuple[Gap, ...] = ()
    applied: bool = False

    def __post_init__(self) -> None:
        """校验源、目标、临时路径和已执行状态。"""
        object.__setattr__(self, "gaps", tuple(self.gaps))
        validate_paths(self.source.parent, (self.source,))
        if self.target is not None:
            validate_paths(self.source.parent, (self.source, self.target))
            if self.target.parent != self.source.parent:
                raise ValueError("只允许同目录改名")
        if self.temporary is not None:
            validate_paths(self.source.parent, (self.temporary,))
            if self.temporary.parent != self.source.parent:
                raise ValueError("临时路径必须在源文件所在目录")
        if self.applied and self.target is None:
            raise ValueError("已执行成员必须有目标名")

    @property
    def can_move(self) -> bool:
        """判断成员是否尚未执行且需要改变文件名。"""
        return (
            not self.applied
            and self.error is None
            and not self.gaps
            and self.target is not None
            and self.stamp is not None
            and str(self.source) != str(self.target)
        )

    @property
    def can_backward(self) -> bool:
        """判断成员是否可以撤销回源文件名。"""
        return self.applied and self.target is not None and self.stamp is not None

    @property
    def ready(self) -> bool:
        """判断待改名成员是否已分配临时路径。"""
        return self.can_move and self.temporary is not None

    @property
    def prepared(self) -> bool:
        """判断成员是否已分配临时路径、进入执行阶段。"""
        return self.temporary is not None

    @property
    def unmatched(self) -> bool:
        """判断成员是否因未匹配任何规则而失败。"""
        error = self.error
        if isinstance(error, UnmatchedError):
            return True
        return isinstance(error, StoredError) and error.type_name == "UnmatchedError"

    @property
    def blocked(self) -> bool:
        """判断成员是否因未解决问题而阻断。"""
        return bool(self.gaps)

    @property
    def failed(self) -> bool:
        """判断成员是否为实际失败，而不是阻断或跳过。"""
        return self.error is not None and not self.blocked

    @property
    def unchanged(self) -> bool:
        """判断成员是否渲染出与原文件名相同的名字。"""
        return (
            not self.applied
            and self.error is None
            and self.target is not None
            and str(self.source) == str(self.target)
        )

    def endpoints(self, direction: "Direction") -> tuple[Path, Path]:
        """按方向返回实际起点和终点。

        Args:
            direction: forward 返回源到目标，backward 返回目标到源。
        Returns:
            起点和终点路径。
        Raises:
            ValueError: 成员没有目标名。
        """
        if self.target is None:
            raise ValueError("没有目标名")
        if direction == "forward":
            return self.source, self.target
        return self.target, self.source


def validate_paths(directory: Path, paths: Iterable[Path | None]) -> None:
    """校验目录与成员路径都在根目录内且不含父级引用。

    Args:
        directory: 操作根目录，必须是规范绝对路径。
        paths: 待校验的文件或临时路径。
    Raises:
        ValueError: 目录或成员路径越界、包含父级引用。
    """
    if not directory.is_absolute() or ".." in directory.parts:
        raise ValueError("目录必须是规范绝对路径")
    if any(
        path is not None
        and (
            not path.is_absolute()
            or ".." in path.parts
            or not path.is_relative_to(directory)
        )
        for path in paths
    ):
        raise ValueError("文件路径越出操作目录")
