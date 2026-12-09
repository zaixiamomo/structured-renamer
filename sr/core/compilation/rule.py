"""规则声明、编译产物与编译器。"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, field_validator

from sr.core.compilation.extension import (
    Extension,
    ExtensionCompiled,
    ExtensionCompiler,
)
from sr.core.compilation.group import Group, GroupCompiled, GroupCompiler
from sr.core.compilation.policy import FieldPolicy
from sr.core.compilation.template import (
    Delimiters,
    Template,
    TemplateCompiled,
    TemplateCompiler,
    TemplateUsage,
)
from sr.core.compilation.transform import Transform
from sr.core.contracts.extender import Extender


class Rule(BaseModel):
    """一条完整的 YAML/JSON 规则声明。"""

    name: str
    transform: Mapping[TemplateUsage, Transform] | None = None
    parse: tuple[Template, ...]
    render: tuple[Template, ...]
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


@dataclass(frozen=True)
class RuleCompiled:
    """规则编译后的匹配、渲染和分组数据。"""

    name: str
    parse: tuple[TemplateCompiled, ...]
    render: tuple[TemplateCompiled, ...]
    group: tuple[GroupCompiled, ...] | None = None
    # 生产者表以输出词段名为键，同一名称可有多个候选节点。
    producers: Mapping[str, tuple[ExtensionCompiled, ...]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    fields: Mapping[str, FieldPolicy] = field(
        default_factory=lambda: MappingProxyType({})
    )


class RuleCompiler:
    """编排模板、分组和拓展的规则编译器。"""

    def __init__(
        self,
        *,
        delimiters: Delimiters,
        extenders: Mapping[str, type[Extender]] | None = None,
    ) -> None:
        """保存规则编译的固定依赖。"""
        self._templates = TemplateCompiler(delimiters)
        self._groups = GroupCompiler()
        self._extensions = ExtensionCompiler(extenders)

    def compile(self, declaration: Rule) -> RuleCompiled:
        """编译整条规则。

        Args:
            declaration: 规则声明。
        Returns:
            RuleCompiled；生产者按输出词段名建立索引。
        Raises:
            ValueError: 分支、分组或拓展声明不合法。
            SyntaxError: 模板或条件表达式语法错误。
        """
        transform = declaration.transform or {}
        parse = tuple(
            self._templates.compile(
                template,
                "parse",
                transform.get("parse"),
            )
            for template in declaration.parse
        )
        render = tuple(
            self._templates.compile(
                template,
                "render",
                transform.get("render"),
            )
            for template in declaration.render
        )
        group = (
            tuple(self._groups.compile(entry) for entry in declaration.group)
            if declaration.group
            else None
        )
        producers: dict[str, list[ExtensionCompiled]] = {}
        for extension in declaration.extensions:
            # 同一输出词段可由多个拓展候选生产，运行时再按 supports() 过滤。
            compiled = self._extensions.compile(extension)
            for token in compiled.outputs.values():
                producers.setdefault(token.name, []).append(compiled)

        return RuleCompiled(
            name=declaration.name,
            parse=parse,
            render=render,
            group=group,
            producers=MappingProxyType(
                {name: tuple(nodes) for name, nodes in producers.items()}
            ),
            fields=MappingProxyType(dict(declaration.fields or {})),
        )
