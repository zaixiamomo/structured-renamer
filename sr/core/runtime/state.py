from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

from sr.core.compilation.token import CompiledToken
from sr.core.resolution.gap import Gap
from sr.core.runtime.errors import FileError

if TYPE_CHECKING:
    from sr.core.compilation.rule import CompiledRule
    from sr.core.compilation.template_branch import CompiledTemplateBranch
    from sr.core.contracts.values import TokenValue


@dataclass(frozen=True, slots=True)
class FileState:
    """单文件在匹配、分组、选择、扩展和组合阶段之间的不可变快照。"""

    rule: CompiledRule | None = None
    parse: CompiledTemplateBranch | None = None
    # 匹配捕获保留原值，后续来源判定不会回写求值器的绑定快照。
    captures: Mapping[str, TokenValue] | None = None
    group: tuple[Path, ...] = ()
    render: CompiledTemplateBranch | None = None
    # 来源策略接受的值在字段准备时优先使用。
    resolved: Mapping[str, TokenValue] | None = None
    # 只有正文全部字段就绪后才能进入组合阶段。
    values: Mapping[str, TokenValue] | None = None
    result: str | None = None
    error: FileError | None = None
    gaps: tuple[Gap, ...] = ()
    path: Path | None = None

    def __post_init__(self) -> None:
        """冻结容器并校验阶段字段的一致性。"""
        # 路径解析由应用适配器完成，核心不能隐式读取当前工作目录。
        if self.path is not None and not self.path.is_absolute():
            raise ValueError(f"文件路径必须为绝对路径：{self.path}")
        for name in ("captures", "resolved", "values"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, MappingProxyType(dict(value)))
        object.__setattr__(self, "group", tuple(self.group))
        object.__setattr__(self, "gaps", tuple(self.gaps))
        if self.result is not None and self.gaps:
            raise ValueError("有未解决问题时不能生成结果")

        matched = (
            self.rule is not None,
            self.parse is not None,
            self.captures is not None,
        )
        if any(matched) and not all(matched):
            raise ValueError("匹配信息必须完整")

        if self.render is not None and (self.rule is None or not self.group):
            raise ValueError("选择正文前必须完成匹配和分组")

        names = (
            {
                part.name
                for part in self.render.template.parts
                if isinstance(part, CompiledToken)
            }
            if self.render is not None
            else set()
        )
        if self.resolved is not None and not set(self.resolved) <= names:
            raise ValueError("判定结果包含正文之外的字段")

        if self.values is not None:
            if self.render is None:
                raise ValueError("准备字段前必须选定正文")
            if self.values.keys() != names:
                raise ValueError("字段必须完整对应所选正文")

        if self.result is not None and self.values is None:
            raise ValueError("生成结果前必须完成字段准备")
