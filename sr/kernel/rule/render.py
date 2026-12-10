"""render 阶段：消费公共字段，生成名称主体。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from sr.kernel.rule.template import TemplateCompiled, TemplateCompiler


@dataclass(frozen=True, slots=True)
class RenderBranch:
    """一条 render 模板声明。"""

    template: str
    transform: str | None = None
    condition: str = ""


@dataclass(frozen=True, slots=True)
class CompiledRenderBranch:
    """一条 render 分支的编译产物。"""

    declaration: RenderBranch
    template: TemplateCompiled

    @property
    def fields(self) -> frozenset[str]:
        """返回模板直接引用的字段。"""
        return self.template.fields

    @property
    def conditional(self) -> bool:
        """判断分支是否带条件。"""
        return bool(self.template.condition.text.strip())

    @property
    def demands(self) -> frozenset[str]:
        """返回必须成功解析的字段。

        条件分支的模板字段只在该分支被选中时才需要；这里只保留
        条件本身需要的字段和无条件分支的模板字段。
        """
        condition = self.template.condition
        condition_required = condition.references - condition.exists_references
        if self.conditional:
            return condition_required
        return self.template.fields | condition_required

    @property
    def optional_demands(self) -> frozenset[str]:
        """返回可选解析的字段。"""
        condition = self.template.condition
        condition_required = condition.references - condition.exists_references
        optional = set(condition.exists_references)
        if self.conditional:
            optional.update(self.template.fields)
        return frozenset(optional - condition_required)

    def render(self, values: Mapping[str, object]) -> str:
        """把字段值组合为名称主体。"""
        return self.template.render(values)


@dataclass(frozen=True, slots=True)
class RenderResult:
    """一个文件的名称主体与使用的字段值。"""

    body: str
    fields: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class CompiledRender:
    """编译后的 render 分支集合。"""

    branches: tuple[CompiledRenderBranch, ...] = ()
    demands: frozenset[str] = frozenset()
    optional_demands: frozenset[str] = frozenset()


class RenderCompiler:
    """把 render 模板声明编译为可执行的组合计划。"""

    def __init__(self) -> None:
        self._templates = TemplateCompiler()

    def compile(
        self,
        branches: tuple[RenderBranch, ...],
        *,
        default_transform: str = "",
    ) -> CompiledRender:
        """编译 render 分支，并保留模板引用的公共字段需求。"""
        if not branches:
            raise ValueError("render 至少需要一条模板")
        compiled: list[CompiledRenderBranch] = []
        demands: set[str] = set()
        optional: set[str] = set()
        for branch in branches:
            transform = (
                default_transform if branch.transform is None else branch.transform
            )
            template = self._templates.compile(
                branch.template,
                "render",
                transform=transform,
                condition=branch.condition,
            )
            compiled_branch = CompiledRenderBranch(branch, template)
            compiled.append(compiled_branch)
            demands.update(compiled_branch.demands)
            optional.update(compiled_branch.optional_demands)
        optional.difference_update(demands)
        return CompiledRender(
            tuple(compiled),
            frozenset(demands),
            frozenset(optional),
        )
