"""绑定阶段：为当前批次创建插件实例。"""

from __future__ import annotations

from dataclasses import dataclass

from sr.kernel.execution.context import ExecutionContext
from sr.kernel.execution.pipeline import Stage
from sr.plugin import PluginCatalog


@dataclass(frozen=True, slots=True)
class BindingStage(Stage):
    """把规则中的插件绑定实例化为运行期插件。"""

    catalog: PluginCatalog

    def process(self, context: ExecutionContext) -> None:
        """按规则绑定创建插件实例并写入上下文。"""
        for binding in context.rule.bindings.plugins:
            options = dict(binding.options)
            options.update(context.option_overrides.get(binding.name, {}))
            try:
                context.plugins[binding.name] = self.catalog.create(
                    binding.name,
                    options=options,
                )
            except Exception as exc:  # noqa: BLE001 - 单插件创建失败必须保留
                context.plugin_errors[binding.name] = str(exc)
