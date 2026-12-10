"""公共字段与插件实例组成的静态依赖图。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from sr.kernel.space.binding import PluginBinding
from sr.kernel.space.field import FieldSpec
from sr.plugin import PluginManifest


@dataclass(frozen=True, slots=True)
class FieldNode:
    """公共字段图中的一个字段节点。

    `producers` / `consumers` 保存插件实例名。同一个插件可以同时出现
    在两者中，表示它消费并生产同一个字段；这是“另一个来源的事实”，
    不是图上的替换边。
    """

    spec: FieldSpec
    producers: tuple[str, ...] = ()
    consumers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PluginNode:
    """公共字段图中的一个插件实例节点。"""

    binding: PluginBinding
    manifest: PluginManifest
    input_fields: tuple[str, ...] = ()
    output_fields: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BindingGraph:
    """一条规则的静态字段总线图。

    图只描述端口与字段的连接，不包含具体文件、`supports()` 结果或
    运行时事实。需求驱动求值在 Resolver 中完成。
    """

    fields: Mapping[str, FieldNode] = field(default_factory=dict)
    plugins: Mapping[str, PluginNode] = field(default_factory=dict)
