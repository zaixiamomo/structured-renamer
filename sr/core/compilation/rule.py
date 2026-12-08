"""规则文档与编译入口。"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from sr.core.compilation.extension import CompiledExtension, Extension
from sr.core.compilation.group import CompiledGroup, Group
from sr.core.compilation.template import TemplateUsage
from sr.core.compilation.template_branch import CompiledTemplateBranch, TemplateBranch
from sr.core.compilation.transform import Transform
from sr.core.contracts.compilable import Compilable
from sr.core.contracts.extender import Extender


class FieldPolicy(BaseModel):
    """一个字段允许与要求的来源。"""

    allowed: tuple[str, ...] = ()
    required: tuple[str, ...] = ()
    policy: Literal["consensus"] = "consensus"

    model_config = ConfigDict(frozen=True, extra="forbid")

    @model_validator(mode="after")
    def _check_sources(self) -> "FieldPolicy":
        """拒绝空来源名与非子集的必要来源。"""
        if any(not source for source in (*self.allowed, *self.required)):
            raise ValueError("来源名不能为空")
        if self.allowed and not set(self.required) <= set(self.allowed):
            raise ValueError("required 必须是 allowed 的子集")
        return self


@dataclass(frozen=True)
class CompiledRule:
    """规则编译后的匹配、渲染和分组数据。"""

    name: str
    parse: tuple[CompiledTemplateBranch, ...]
    render: tuple[CompiledTemplateBranch, ...]
    group: tuple[CompiledGroup, ...] | None = None
    # 生产者表以输出词段名为键，同一名称可有多个候选节点。
    producers: Mapping[str, tuple[CompiledExtension, ...]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    fields: Mapping[str, FieldPolicy] = field(
        default_factory=lambda: MappingProxyType({})
    )


class Rule(BaseModel, Compilable[CompiledRule]):
    """一条完整的 YAML 规则声明。"""

    name: str
    transform: Mapping[TemplateUsage, Transform] | None = None
    parse: tuple[TemplateBranch, ...]
    render: tuple[TemplateBranch, ...]
    group: tuple[Group, ...] | None = None
    extensions: tuple[Extension, ...] = ()
    fields: Mapping[str, FieldPolicy] | None = None

    model_config = ConfigDict(frozen=True, extra="forbid")

    @field_validator("group", mode="before")
    @classmethod
    def _group_entries(cls, value: object) -> object:
        """允许单个 Group 简写为一项。"""
        return (value,) if isinstance(value, Group) else value

    @field_validator("fields")
    @classmethod
    def _field_names(
        cls, value: Mapping[str, FieldPolicy] | None
    ) -> Mapping[str, FieldPolicy] | None:
        """要求字段策略使用普通标识符作为名称。"""
        if value is None:
            return None
        for name in value:
            if not name.isidentifier():
                raise ValueError(f"字段名必须是合法标识符：{name!r}")
        return value

    def compile(
        self,
        *,
        extenders: Mapping[str, type[Extender]] | None = None,
    ) -> CompiledRule:
        """编译整条规则。

        Args:
            extenders: 完整能力名到拓展类的映射；存在拓展声明时必须提供。
        Returns:
            CompiledRule；生产者按输出词段名建立索引。
        Raises:
            ValueError: 分支、分组或拓展声明不合法。
            SyntaxError: 分支表达式语法错误。
        """
        transform = self.transform or {}
        parse = tuple(
            branch.compile("parse", default_transform=transform.get("parse"))
            for branch in self.parse
        )
        render = tuple(
            branch.compile("render", default_transform=transform.get("render"))
            for branch in self.render
        )
        group = tuple(entry.compile() for entry in self.group) if self.group else None
        producers: dict[str, list[CompiledExtension]] = {}
        for extension in self.extensions:
            # 同一输出词段可由多个拓展候选生产，运行时再按 supports() 过滤。
            compiled = extension.compile(extenders=extenders)
            for token in compiled.outputs.values():
                producers.setdefault(token.name, []).append(compiled)

        return CompiledRule(
            name=self.name,
            parse=parse,
            render=render,
            group=group,
            producers=MappingProxyType(
                {name: tuple(nodes) for name, nodes in producers.items()}
            ),
            fields=MappingProxyType(dict(self.fields or {})),
        )
