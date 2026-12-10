"""把旧 Extender 插件桥接为新内核 Plugin。"""

from __future__ import annotations

from collections.abc import Mapping

from sr.adapters.legacy.plugins.catalog import PluginCatalog as LegacyPluginCatalog
from sr.core.contracts.extender import Extender
from sr.core.contracts.system import SystemField
from sr.core.contracts.values import TokenValue
from sr.plugin import (
    Plugin,
    PluginContext,
    PluginManifest,
    PluginResult,
    Port,
)


class ExtenderPlugin:
    """把旧 Extender 实例适配为新内核 Plugin。"""

    def __init__(self, instance: Extender, manifest: PluginManifest) -> None:
        """保存旧能力实例和它在新内核中的端口清单。"""
        self.manifest = manifest
        self._instance = instance

    def supports(self, context: PluginContext) -> bool:
        """按旧契约的系统字段判断能力是否适用。"""
        return self._instance.supports(
            _system_values(self._instance.system_bindings, context)
        )

    def run(
        self,
        inputs: Mapping[str, object],
        options: Mapping[str, object],
        context: PluginContext,
    ) -> PluginResult:
        """把新内核输入转换为旧 TokenValue 并执行旧能力。"""
        input_values = {
            port: TokenValue(value=str(value), raw=str(value), operations=())
            for port, value in inputs.items()
        }
        outputs = self._instance.extend(
            input_values,
            _system_values(self._instance.system_bindings, context),
            options=options,
        )
        result: dict[str, object] = {}
        for port in self.manifest.outputs:
            token = outputs.get(port.name)
            if token is None:
                raise ValueError(f"拓展缺少输出端口：{port.name}")
            if not isinstance(token, TokenValue):
                raise TypeError(f"拓展输出必须是 TokenValue：{port.name}")
            result[port.name] = token.value
        return PluginResult(outputs=result)


class ExtenderCatalog:
    """把旧插件目录适配为新内核 PluginCatalog。"""

    def __init__(self, catalog: LegacyPluginCatalog) -> None:
        """保存旧插件目录。"""
        self._catalog = catalog

    def manifest(self, name: str) -> PluginManifest:
        """返回按新内核端口描述的能力清单。"""
        full_name = self._resolve(name)
        return _manifest(name, self._catalog.extenders[full_name])

    def create(self, name: str, *, options: Mapping[str, object]) -> Plugin:
        """按旧目录创建单次运行使用的能力实例。"""
        full_name = self._resolve(name)
        instances = self._catalog.create_batch((full_name,))
        return ExtenderPlugin(
            instances[full_name],
            _manifest(name, self._catalog.extenders[full_name]),
        )

    def _resolve(self, name: str) -> str:
        """把规则里的插件名解析为旧目录的完整名称。"""
        base = name.split("#", 1)[0]
        if base in self._catalog.extenders:
            return base
        builtin = f"builtin:{base}"
        if builtin in self._catalog.extenders:
            return builtin
        matches = sorted(
            full_name
            for full_name in self._catalog.extenders
            if full_name.endswith(f":{base}")
        )
        if not matches:
            raise ValueError(f"未知插件：{base}")
        if len(matches) > 1:
            raise ValueError(f"插件名不唯一：{base}；候选：{'、'.join(matches)}")
        return matches[0]


def _manifest(name: str, extender_type: type[Extender]) -> PluginManifest:
    """把旧能力的端口声明转换为新内核清单。"""
    return PluginManifest(
        name=name,
        inputs=tuple(Port(port) for port in extender_type.input_ports),
        outputs=tuple(Port(port) for port in extender_type.output_ports),
    )


def _system_values(
    bindings: Mapping[str, SystemField],
    context: PluginContext,
) -> dict[str, object]:
    """按旧系统字段声明从插件上下文读取值。"""
    return {port: _read(field, context) for port, field in bindings.items()}


def _read(field: SystemField, context: PluginContext) -> object:
    """读取一个系统字段。"""
    if field is SystemField.FILE_PATH:
        return context.path
    if field is SystemField.FILE_NAME:
        return context.path.name
    if field is SystemField.FILE_STEM:
        return context.path.stem
    if field is SystemField.FILE_SUFFIX:
        return context.suffix or context.path.suffix
    if field is SystemField.FILE_PARENT:
        return context.path.parent
    if field is SystemField.FILE_PARENT_NAME:
        return context.path.parent.name
    if field is SystemField.GROUP_MEMBERS:
        return context.group
    if field is SystemField.RULE_NAME:
        return str(context.metadata.get("rule_name", ""))
    raise ValueError(f"未知系统字段：{field.value}")
