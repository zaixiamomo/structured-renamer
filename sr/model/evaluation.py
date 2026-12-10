"""求值器出口的逐文件观测。

这些类型是引擎与宿主之间唯一的数据契约：引擎只报告发生了什么，
不决定任务状态；任务状态由 application.policy 判定。
"""

from dataclasses import dataclass

from sr.model.gap import Gap


@dataclass(frozen=True, slots=True)
class Produced:
    """已产出名称主体；gaps 是名字可用但仍需补证的软缺口。"""

    stem: str
    gaps: tuple[Gap, ...] = ()

    def __post_init__(self) -> None:
        """冻结缺口容器。"""
        object.__setattr__(self, "gaps", tuple(self.gaps))


@dataclass(frozen=True, slots=True)
class Blocked:
    """缺少可补证字段，无法产出名字。"""

    gaps: tuple[Gap, ...]
    message: str = ""

    def __post_init__(self) -> None:
        """冻结缺口容器。"""
        object.__setattr__(self, "gaps", tuple(self.gaps))


@dataclass(frozen=True, slots=True)
class Unmatched:
    """没有任何规则分支匹配。"""

    reason: str = ""
    stage: str | None = None


@dataclass(frozen=True, slots=True)
class Failed:
    """求值器内部失败，无法产出名字。"""

    message: str
    stage: str | None = None


@dataclass(frozen=True, slots=True)
class Skipped:
    """按规则跳过，不产生改名。"""

    reason: str = ""


Evaluation = Produced | Blocked | Unmatched | Failed | Skipped
