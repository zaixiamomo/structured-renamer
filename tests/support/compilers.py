"""测试共享的编译器。"""

from collections.abc import Mapping

from sr.core.compilation.extension import ExtensionCompiler
from sr.core.compilation.group import GroupCompiler
from sr.core.compilation.rule import RuleCompiler
from sr.core.compilation.template import Delimiters, TemplateCompiler
from sr.core.compilation.token import TokenCompiler
from sr.core.contracts.extender import Extender
from tests.support.delimiters import TEST_DELIMITERS


def token_compiler() -> TokenCompiler:
    """创建使用内置 DSL 的词段编译器。"""
    return TokenCompiler()


def template_compiler(
    delimiters: Delimiters = TEST_DELIMITERS,
) -> TemplateCompiler:
    """创建测试用模板编译器。"""
    return TemplateCompiler(delimiters)


def group_compiler() -> GroupCompiler:
    """创建测试用分组编译器。"""
    return GroupCompiler()


def extension_compiler(
    extenders: Mapping[str, type[Extender]] | None = None,
) -> ExtensionCompiler:
    """创建测试用拓展编译器。"""
    return ExtensionCompiler(extenders)


def rule_compiler(
    extenders: Mapping[str, type[Extender]] | None = None,
) -> RuleCompiler:
    """创建使用默认定界符的规则编译器。"""
    return RuleCompiler(delimiters=TEST_DELIMITERS, extenders=extenders)


__all__ = [
    "extension_compiler",
    "group_compiler",
    "rule_compiler",
    "template_compiler",
    "token_compiler",
]
