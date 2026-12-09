"""模板文本的声明与编译。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

from sr.core.compilation.condition import (
    Condition,
    ConditionCompiled,
    ConditionCompiler,
)
from sr.core.compilation.token import Token, TokenCompiled, TokenCompiler
from sr.core.compilation.transform import (
    Transform,
    TransformCompiled,
    TransformCompiler,
)
from sr.core.contracts.values import TokenValue

if TYPE_CHECKING:
    from sr.core.runtime.state import FileState

TemplateUsage = Literal["parse", "render"]

# 反斜杠可以转义这些字符；定界符由调用方显式提供。
ESCAPABLE_TEMPLATE_CHARS = frozenset("{}/\\")


@dataclass(frozen=True)
class Delimiters:
    """全局模板定界符。"""

    open: str
    close: str

    def __post_init__(self) -> None:
        """校验定界符是不同且非保留的单字符。

        Raises:
            TypeError: 定界符不是字符串。
            ValueError: 定界符为空、不是单个字符、相同或使用保留字符。
        """
        if type(self.open) is not str or type(self.close) is not str:
            raise TypeError("模板定界符必须是字符串")
        if len(self.open) != 1 or len(self.close) != 1:
            raise ValueError("模板定界符必须是单个字符")
        if self.open == self.close:
            raise ValueError("模板定界符不能相同")
        if self.open in "/\\" or self.close in "/\\":
            raise ValueError("模板定界符不能使用保留字符 / 或 \\")


class Template(BaseModel):
    """parse/render 列表中的模板声明。"""

    text: str
    transform: Transform | None = None
    condition: Condition | None = None

    model_config = ConfigDict(frozen=True, extra="forbid")


@dataclass(frozen=True)
class LiteralText:
    """模板中的字面量片段。"""

    text: str


@dataclass(frozen=True, eq=False)
class TemplateCompiled:
    """模板编译后的片段、匹配模式、加工和条件。"""

    parts: tuple[TokenCompiled | LiteralText, ...]
    pattern: re.Pattern[str] | None
    transform: TransformCompiled
    condition: ConditionCompiled | None = None

    def match(
        self, text: str, *, file: FileState | None = None
    ) -> dict[str, TokenValue] | None:
        """先应用模板加工，再匹配文本并检查条件。

        Args:
            text: 待匹配的文本。
            file: 条件引用系统字段时使用的 FileState。
        Returns:
            字段名到 TokenValue 的映射；不匹配或条件为假时返回 None。
        """
        text = self.transform.clean(text)
        if self.pattern is None:
            return None
        match = self.pattern.fullmatch(text)
        if match is None:
            return None
        captures: dict[str, TokenValue] = {}
        for index, part in enumerate(self.parts):
            if not isinstance(part, TokenCompiled) or part.name == "_":
                # 忽略词段没有捕获组，也不进入字段。
                continue
            # 捕获组按片段序号命名，避免字段名进入正则语法。
            raw = match.group(f"t{index}")
            captures[part.name] = TokenValue(
                value=part.apply(raw, convert=False),
                raw=raw,
                operations=part.transform.cleaners,
            )
        # 条件只看到字段的计算值，不携带 TokenValue。
        fields = {name: capture.value for name, capture in captures.items()}
        if self.condition is not None and not self.condition.evaluate(
            fields, file=file
        ):
            return None
        return captures


class TemplateCompiler:
    """按用途和定界符编译模板声明。"""

    def __init__(self, delimiters: Delimiters) -> None:
        """保存定界符并创建模板 DSL 所需的子编译器。"""
        self._delimiters = delimiters
        self._tokens = TokenCompiler()
        self._transforms = TransformCompiler()
        self._conditions = ConditionCompiler()

    def compile(
        self,
        declaration: Template,
        usage: TemplateUsage,
        default_transform: Transform | None = None,
    ) -> TemplateCompiled:
        """按用途编译模板。

        Args:
            declaration: 模板声明。
            usage: parse 生成匹配模式，render 只保留片段序列。
            default_transform: 声明未指定加工链时使用的默认加工。
        Returns:
            TemplateCompiled。
        Raises:
            ValueError: 转义、定界符或词段不合法。
            SyntaxError: 加工表达式语法错误。
        """
        transform = (
            declaration.transform
            if declaration.transform is not None
            else (default_transform or Transform(""))
        )
        if usage == "parse":
            return self._compile_parse(declaration, transform)
        return self._compile_render(declaration, transform)

    def _compile_parse(
        self, declaration: Template, transform: Transform
    ) -> TemplateCompiled:
        """编译 parse 模板并校验忽略词段。"""
        parts = self._compile_parts(declaration)
        self._check_duplicates(parts)
        if any(
            isinstance(part, TokenCompiled)
            and part.name == "_"
            and part.transform.cleaners
            for part in parts
        ):
            raise ValueError("忽略词段不支持加工链")
        return TemplateCompiled(
            parts=parts,
            pattern=self._compile_pattern(parts),
            transform=self._transforms.compile(transform),
            condition=self._compile_condition(declaration),
        )

    def _compile_render(
        self, declaration: Template, transform: Transform
    ) -> TemplateCompiled:
        """编译 render 模板，拒绝忽略词段。"""
        parts = self._compile_parts(declaration)
        if any(isinstance(part, TokenCompiled) and part.name == "_" for part in parts):
            raise ValueError("忽略词段只能用于 parse 模板")
        return TemplateCompiled(
            parts=parts,
            pattern=None,
            transform=self._transforms.compile(transform),
            condition=self._compile_condition(declaration),
        )

    def _compile_condition(self, declaration: Template) -> ConditionCompiled | None:
        """编译模板条件；未声明时返回 None。"""
        return (
            self._conditions.compile(declaration.condition)
            if declaration.condition is not None
            else None
        )

    def _compile_parts(
        self, declaration: Template
    ) -> tuple[TokenCompiled | LiteralText, ...]:
        """扫描定界符、转义和词段片段。"""
        delimiters = self._delimiters
        parts: list[TokenCompiled | LiteralText] = []
        literal: list[str] = []
        escapable = ESCAPABLE_TEMPLATE_CHARS | {delimiters.open, delimiters.close}
        position = 0

        while position < len(declaration.text):
            char = declaration.text[position]
            if char == "\\":
                if position + 1 == len(declaration.text):
                    raise ValueError("模板以转义符 \\ 结尾")
                escaped = declaration.text[position + 1]
                if escaped not in escapable:
                    raise ValueError(f"非法转义序列：\\{escaped}")
                literal.append(escaped)
                position += 2
                continue
            if char == "/":
                raise ValueError("模板中的 / 是路径保留符号，请写成 \\/")
            if char == delimiters.open:
                if literal:
                    parts.append(LiteralText("".join(literal)))
                    literal = []
                end = declaration.text.find(delimiters.close, position + 1)
                if end == -1:
                    raise ValueError("模板词段缺少闭合定界符")
                # 定界符之间的内容交给词段编译器，模板层不再处理转义。
                parts.append(
                    self._tokens.compile(
                        Token(declaration.text[position + 1 : end]), "transform"
                    )
                )
                position = end + 1
                continue
            if char == delimiters.close:
                raise ValueError(
                    f"模板出现意外的闭合定界符 {delimiters.close}，请写成 "
                    f"\\{delimiters.close}"
                )
            literal.append(char)
            position += 1

        if literal:
            parts.append(LiteralText("".join(literal)))
        return tuple(parts)

    def _check_duplicates(self, parts: tuple[TokenCompiled | LiteralText, ...]) -> None:
        """拒绝重复的具名字段。"""
        names: set[str] = set()
        for part in parts:
            # _ 是忽略词段，可以重复出现。
            if isinstance(part, TokenCompiled) and part.name != "_":
                if part.name in names:
                    raise ValueError(f"重复字段名称：{part.name}")
                names.add(part.name)

    def _compile_pattern(
        self, parts: tuple[TokenCompiled | LiteralText, ...]
    ) -> re.Pattern[str]:
        """把片段拼成完整匹配的正则。"""
        fragments: list[str] = []
        for index, part in enumerate(parts):
            if isinstance(part, LiteralText):
                fragments.append(re.escape(part.text))
                continue

            # 有类别的词段限制在类别范围内，否则匹配任意字符。
            ranges = part.classify.ranges if part.classify is not None else ""
            if ranges:
                capture = f"[{ranges}]+?"
            else:
                capture = r"[\s\S]+?"
            # 非贪婪配合 fullmatch，让前面的字段尽量短；忽略词段用非捕获组。
            fragments.append(
                f"(?:{capture})" if part.name == "_" else f"(?P<t{index}>{capture})"
            )

        return re.compile("".join(fragments))
