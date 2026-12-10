"""规则声明、编译产物与编译器。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from sr.kernel.rule.group import CompiledGroup, GroupCompiler, GroupSpec
from sr.kernel.rule.parse import CompiledParse, ParseBranch, ParseCompiler
from sr.kernel.rule.render import CompiledRender, RenderBranch, RenderCompiler
from sr.kernel.space.binding import Bindings, PluginBinding
from sr.kernel.space.field import FieldPolicy


@dataclass(frozen=True, slots=True)
class Rule:
    """用户编写的一条规则。

    `parse` / `render` / `group` 保持现有规则语法；`plugins` 是插件命名
    空间到公共字段的绑定；`fields` 是可选覆盖，不是普通规则的必填项。
    """

    name: str
    parse: tuple[ParseBranch, ...]
    render: tuple[RenderBranch, ...]
    transform: Mapping[str, str] = field(default_factory=dict)
    group: tuple[GroupSpec, ...] = ()
    plugins: tuple[PluginBinding, ...] = ()
    fields: Mapping[str, FieldPolicy] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class CompiledRule:
    """规则编译后的静态数据。"""

    name: str
    parse: CompiledParse
    render: CompiledRender
    group: CompiledGroup = field(default_factory=CompiledGroup)
    bindings: Bindings = field(default_factory=Bindings)
    fields: Mapping[str, FieldPolicy] = field(default_factory=dict)


class RuleCompiler:
    """编译 parse、render、group 与插件绑定。"""

    def __init__(self) -> None:
        self._parse = ParseCompiler()
        self._render = RenderCompiler()
        self._group = GroupCompiler()

    def compile(self, rule: Rule) -> CompiledRule:
        """校验规则并生成公共字段空间与绑定集合。"""
        if not rule.name:
            raise ValueError("规则必须有名称")
        unknown_transform = set(rule.transform) - {"parse", "render"}
        if unknown_transform:
            raise ValueError(f"未知 transform 段：{sorted(unknown_transform)}")
        for name, policy in rule.fields.items():
            if not name.isidentifier():
                raise ValueError(f"字段名必须是合法标识符：{name!r}")
            if policy.policy != "consensus":
                raise ValueError(f"字段 {name} 暂不支持策略：{policy.policy}")
            if policy.allowed and not set(policy.required) <= set(policy.allowed):
                raise ValueError(f"字段 {name} 的 required 必须是 allowed 的子集")
        parse = self._parse.compile(
            rule.parse,
            default_transform=rule.transform.get("parse") or "",
        )
        render = self._render.compile(
            rule.render,
            default_transform=rule.transform.get("render") or "",
        )
        group = self._group.compile(rule.group)
        bindings = self._compile_bindings(rule.plugins)
        return CompiledRule(
            name=rule.name,
            parse=parse,
            render=render,
            group=group,
            bindings=bindings,
            fields=dict(rule.fields),
        )

    def _compile_bindings(
        self,
        plugins: tuple[PluginBinding, ...],
    ) -> Bindings:
        """校验插件名、端口绑定和重复项。"""
        names: set[str] = set()
        for binding in plugins:
            if not binding.name:
                raise ValueError("插件名不能为空")
            if binding.name in names:
                raise ValueError(f"插件名重复：{binding.name}")
            names.add(binding.name)
            for port_binding in (*binding.inputs, *binding.outputs):
                if not port_binding.port.isidentifier():
                    raise ValueError(
                        f"插件 {binding.name} 的端口不是合法标识符："
                        f"{port_binding.port!r}"
                    )
                if not port_binding.field.isidentifier():
                    raise ValueError(
                        f"插件 {binding.name} 绑定的字段不是合法标识符："
                        f"{port_binding.field!r}"
                    )
            output_fields = [item.field for item in binding.outputs]
            if len(output_fields) != len(set(output_fields)):
                raise ValueError(f"插件 {binding.name} 的多个输出端口绑定了同一字段")
        return Bindings(tuple(plugins))
