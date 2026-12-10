"""规则中插件端口到公共字段的绑定。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class PortBinding:
    """一个插件端口绑定到公共字段。

    `field` 是公共空间中的名字，不是插件内部名字。两个插件把端口绑定
    到同一个字段，表示它们通过同一条字段总线相连。方向由所在的
    `inputs` / `outputs` 元组决定，不在单条绑定上重复。
    `transform` 是该端口进入或离开插件时应用的加工链。
    """

    port: str
    field: str
    transform: str = ""


@dataclass(frozen=True, slots=True)
class PluginBinding:
    """规则中启用一个插件命名空间，并声明它的公共端口。

    `name` 同时是插件名和规则里的命名空间；内核按这个名字找到插件的
    manifest。插件内部接线不在这里出现。
    """

    name: str
    inputs: tuple[PortBinding, ...] = ()
    outputs: tuple[PortBinding, ...] = ()
    options: Mapping[str, object] = field(default_factory=dict)
    # 规则里的实例别名可能带 #N 后缀，source 保留旧插件名用于字段来源。
    source: str = ""


@dataclass(frozen=True, slots=True)
class Bindings:
    """一条规则的全部插件实例绑定。"""

    plugins: tuple[PluginBinding, ...] = ()
