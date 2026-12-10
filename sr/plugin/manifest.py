"""插件对外暴露的静态接口声明。"""

from __future__ import annotations

from dataclasses import dataclass, field

from sr.plugin.field import FieldType


@dataclass(frozen=True, slots=True)
class Port:
    """插件对外暴露的一个端口。

    端口名属于插件命名空间；规则负责把它绑定到公共字段。
    输入端口表示消费一个字段，输出端口表示向字段发布事实。
    """

    name: str
    type: FieldType = FieldType.TEXT
    required: bool = True
    description: str = ""


@dataclass(frozen=True, slots=True)
class OptionSpec:
    """插件实例选项的声明。"""

    name: str
    type: FieldType = FieldType.TEXT
    required: bool = True
    default: object | None = None
    description: str = ""


@dataclass(frozen=True, slots=True)
class PluginManifest:
    """插件命名空间对公共空间暴露的完整接口。

    插件内部可以有任意多的能力与接线，但内核只认识这里的端口和选项。
    有副作用的插件应在 `effects` 中声明，供规则启用和预览阶段判断。
    """

    name: str
    inputs: tuple[Port, ...] = ()
    outputs: tuple[Port, ...] = ()
    options: tuple[OptionSpec, ...] = ()
    effects: frozenset[str] = field(default_factory=frozenset)
    description: str = ""
