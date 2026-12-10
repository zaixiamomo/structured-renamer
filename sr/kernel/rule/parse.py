"""parse 阶段：规则侧保持模板语法，内核内部视为 source 命名空间。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from sr.kernel.rule.condition import FileInfo
from sr.kernel.rule.template import TemplateCompiled, TemplateCompiler


@dataclass(frozen=True, slots=True)
class ParseBranch:
    """一条 parse 模板声明。"""

    template: str
    transform: str | None = None
    condition: str = ""


@dataclass(frozen=True, slots=True)
class CompiledParseBranch:
    """一条 parse 分支的编译产物。"""

    declaration: ParseBranch
    template: TemplateCompiled

    @property
    def fields(self) -> frozenset[str]:
        """返回该分支捕获的字段。"""
        return self.template.fields

    def match(
        self,
        text: str,
        *,
        file: FileInfo | None = None,
    ) -> Mapping[str, str] | None:
        """匹配名称主体。"""
        return self.template.match(text, file=file)

    def match_score(
        self,
        text: str,
        *,
        file: FileInfo | None = None,
    ) -> tuple[Mapping[str, str], float] | None:
        """匹配名称主体并返回分支具体度。"""
        return self.template.match_score(text, file=file)


@dataclass(frozen=True, slots=True)
class ParseResult:
    """一个文件命中的 parse 分支与捕获值。"""

    branch: CompiledParseBranch
    captures: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class CompiledParse:
    """编译后的 parse 分支集合。"""

    branches: tuple[CompiledParseBranch, ...] = ()
    captures: frozenset[str] = frozenset()


class ParseCompiler:
    """把 parse 模板声明编译为可执行的匹配计划。"""

    def __init__(self) -> None:
        self._templates = TemplateCompiler()

    def compile(
        self,
        branches: tuple[ParseBranch, ...],
        *,
        default_transform: str = "",
    ) -> CompiledParse:
        """编译 parse 分支，并保留分支条件与字段来源信息。"""
        if not branches:
            raise ValueError("parse 至少需要一条模板")
        compiled: list[CompiledParseBranch] = []
        captures: set[str] = set()
        for branch in branches:
            transform = (
                default_transform if branch.transform is None else branch.transform
            )
            template = self._templates.compile(
                branch.template,
                "parse",
                transform=transform,
                condition=branch.condition,
            )
            compiled.append(CompiledParseBranch(branch, template))
            captures.update(template.fields)
        return CompiledParse(tuple(compiled), frozenset(captures))
