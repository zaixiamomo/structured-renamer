"""把规则绑定与插件清单组装为静态字段图。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from sr.kernel.rule.rule import CompiledRule
from sr.kernel.space.binding import PluginBinding
from sr.kernel.space.field import FieldSpec, FieldStage
from sr.kernel.wiring.graph import BindingGraph, FieldNode, PluginNode
from sr.plugin import PluginManifest


class GraphBuilder(Protocol):
    """静态字段图的构建入口。"""

    def build(
        self,
        rule: CompiledRule,
        *,
        manifests: Mapping[str, PluginManifest],
    ) -> BindingGraph:
        """校验端口方向、类型与必填关系，并生成字段总线图。"""
        ...


class DefaultGraphBuilder:
    """按插件清单校验绑定并生成字段总线图。"""

    def build(
        self,
        rule: CompiledRule,
        *,
        manifests: Mapping[str, PluginManifest],
    ) -> BindingGraph:
        """校验端口方向、类型与必填关系，并生成字段总线图。"""
        fields: dict[str, FieldSpec] = {
            name: FieldSpec(
                name=name,
                stage=FieldStage.PARSE,
                declared_by="parse",
            )
            for name in rule.parse.captures
        }
        nodes: dict[str, PluginNode] = {}
        producers: dict[str, list[str]] = {}
        consumers: dict[str, list[str]] = {}

        for binding in rule.bindings.plugins:
            manifest = manifests.get(binding.name)
            if manifest is None:
                available = ", ".join(sorted(manifests)) or "无"
                raise ValueError(f"未知插件：{binding.name}；可用插件：{available}")
            self._check_ports(binding.name, manifest, binding)
            input_fields = tuple(item.field for item in binding.inputs)
            output_fields = tuple(item.field for item in binding.outputs)
            nodes[binding.name] = PluginNode(
                binding=binding,
                manifest=manifest,
                input_fields=input_fields,
                output_fields=output_fields,
            )
            for item in binding.inputs:
                consumers.setdefault(item.field, []).append(binding.name)
            for item in binding.outputs:
                producers.setdefault(item.field, []).append(binding.name)
                port = next(port for port in manifest.outputs if port.name == item.port)
                previous = fields.get(item.field)
                if previous is not None and previous.type != port.type:
                    raise ValueError(
                        f"字段 {item.field} 的类型冲突："
                        f"{previous.type.value} 与 {port.type.value}"
                    )
                fields[item.field] = FieldSpec(
                    name=item.field,
                    type=port.type,
                    stage=FieldStage.RESOLVE,
                    declared_by=binding.name,
                )

        for demand in rule.render.demands:
            fields.setdefault(
                demand,
                FieldSpec(
                    name=demand,
                    stage=FieldStage.RENDER,
                    declared_by="render",
                ),
            )
        # 显式字段策略允许外部事实（如 human）提供值，不要求静态生产者。
        external = set(rule.fields)

        for binding in rule.bindings.plugins:
            manifest = manifests[binding.name]
            bound_inputs = dict.fromkeys(item.port for item in binding.inputs)
            for port in manifest.inputs:
                if port.required and port.name not in bound_inputs:
                    raise ValueError(
                        f"插件 {binding.name} 的必需输入端口未绑定：{port.name}"
                    )
            for item in binding.inputs:
                if (
                    item.field not in rule.parse.captures
                    and item.field not in producers
                    and item.field not in external
                ):
                    port = next(
                        port for port in manifest.inputs if port.name == item.port
                    )
                    if port.required:
                        raise ValueError(
                            f"插件 {binding.name} 的输入字段没有生产者：{item.field}"
                        )

        field_nodes: dict[str, FieldNode] = {}
        for name, spec in fields.items():
            field_nodes[name] = FieldNode(
                spec=spec,
                producers=tuple(producers.get(name, ())),
                consumers=tuple(consumers.get(name, ())),
            )
        return BindingGraph(fields=field_nodes, plugins=nodes)

    @staticmethod
    def _check_ports(
        name: str,
        manifest: PluginManifest,
        binding: PluginBinding,
    ) -> None:
        """校验绑定中的端口名和重复项。"""
        inputs = tuple(binding.inputs)
        outputs = tuple(binding.outputs)
        input_names = {port.name for port in manifest.inputs}
        output_names = {port.name for port in manifest.outputs}
        seen_inputs: set[str] = set()
        for item in inputs:
            if item.port not in input_names:
                raise ValueError(f"插件 {name} 没有输入端口：{item.port}")
            if item.port in seen_inputs:
                raise ValueError(f"插件 {name} 的输入端口重复：{item.port}")
            seen_inputs.add(item.port)
        seen_outputs: set[str] = set()
        for item in outputs:
            if item.port not in output_names:
                raise ValueError(f"插件 {name} 没有输出端口：{item.port}")
            if item.port in seen_outputs:
                raise ValueError(f"插件 {name} 的输出端口重复：{item.port}")
            seen_outputs.add(item.port)
