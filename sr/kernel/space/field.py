"""公共字段空间的定义。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

from sr.plugin.field import FieldType


class FieldStage(str, Enum):
    """字段在规则阶段中的可用位置。"""

    PARSE = "parse"
    GROUP = "group"
    RESOLVE = "resolve"
    RENDER = "render"


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """一个公共字段的语义声明。

    同一字段名在整条规则内表示同一个逻辑值；不同插件把端口绑定到
    同名字段时，内核把它们视为同一条字段总线。
    """

    name: str
    type: FieldType = FieldType.TEXT
    stage: FieldStage = FieldStage.RESOLVE
    description: str = ""
    declared_by: str = "core"


@dataclass(frozen=True, slots=True)
class FieldPolicy:
    """字段级决策的可选覆盖。

    普通规则不需要声明；默认策略由绑定图与共识决策决定。
    `allowed` / `required` 只保留给确实需要限制来源的边角场景，
    `prefer` 暂不实现。
    """

    allowed: tuple[str, ...] = ()
    required: tuple[str, ...] = ()
    policy: str = "consensus"


@dataclass(frozen=True, slots=True)
class FieldSpace:
    """一条规则使用的公共字段表。"""

    fields: Mapping[str, FieldSpec] = field(default_factory=dict)
