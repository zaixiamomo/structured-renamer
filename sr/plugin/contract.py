"""插件作者契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from sr.plugin.manifest import PluginManifest


@dataclass(frozen=True, slots=True)
class PluginContext:
    """插件单次调用可读取的文件上下文。"""

    path: Path
    suffix: str
    group: tuple[Path, ...] = ()
    metadata: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Violation:
    """插件内部验证节点返回的一条否定结果。

    `fields` 使用插件端口名，内核按当前绑定把它们映射回公共字段。
    验证只说明关系不成立，不提供“正确值”。
    """

    code: str
    reason: str
    fields: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PluginResult:
    """插件单次调用的输出与验证结果。

    键是插件自己的输出端口名，不是公共字段名；内核负责按规则绑定
    把输出端口转换为公共字段上的事实。只要 `violations` 非空，内核
    就不会发布本次输出，而是把违规转成缺口。
    """

    outputs: Mapping[str, object] = field(default_factory=dict)
    violations: tuple[Violation, ...] = ()


class Plugin(Protocol):
    """插件实例的执行契约。"""

    manifest: PluginManifest

    def supports(self, context: PluginContext) -> bool:
        """判断插件是否适用于当前文件。

        返回 False 表示不适用，不是失败；不适用不会被记为缺口。
        """
        ...

    def run(
        self,
        inputs: Mapping[str, object],
        options: Mapping[str, object],
        context: PluginContext,
    ) -> PluginResult:
        """用公共字段值和实例选项产出输出端口值。

        `inputs` 的键是输入端口名，值是该端口绑定的公共字段在当前
        文件上的决策结果。插件不应读取或修改公共字段本身。

        插件内部可以有自己的能力节点和验证节点；验证失败时不要抛
        异常，而应返回 `PluginResult(violations=...)`，让内核生成缺口。
        """
        ...
