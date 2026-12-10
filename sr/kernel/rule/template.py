"""parse / render 模板的词段、匹配与组合。"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from sr.kernel.rule.condition import ConditionCompiled, ConditionCompiler, FileInfo
from sr.kernel.rule.transform import TransformCompiled, TransformCompiler

TemplateUsage = Literal["parse", "render"]

_ALPHABET = 0x110000
_LOG_ALPHABET = math.log2(_ALPHABET)
_CLASSIFIERS = {
    "digits": "0-9",
    "en": "a-zA-Z",
    "cn": "\u4e00-\u9fff",
}


@dataclass(frozen=True, slots=True)
class LiteralText:
    """模板中的字面量片段。"""

    text: str


@dataclass(frozen=True, slots=True)
class TokenCompiled:
    """模板中的具名词段。"""

    name: str
    qualifier: str | None
    transform: TransformCompiled

    def apply(self, text: str) -> str:
        """应用词段加工。"""
        if type(text) is not str:
            raise TypeError("词段输入必须是 str")
        return self.transform.clean(text)

    def convert(self, text: str) -> object:
        """按词段限定符转换类型。"""
        value = self.apply(text)
        if self.qualifier == "int":
            return int(value)
        return value


@dataclass(frozen=True, slots=True)
class TemplateCompiled:
    """一个 parse 或 render 编译后的模板。"""

    text: str
    parts: tuple[TokenCompiled | LiteralText, ...]
    pattern: re.Pattern[str] | None
    transform: TransformCompiled
    condition: ConditionCompiled
    fields: frozenset[str] = frozenset()

    def match(
        self,
        text: str,
        *,
        file: FileInfo | None = None,
    ) -> Mapping[str, str] | None:
        """匹配文本并返回捕获字段；不匹配或条件为假时返回 None。"""
        matched = self.match_score(text, file=file)
        return None if matched is None else matched[0]

    def match_score(
        self,
        text: str,
        *,
        file: FileInfo | None = None,
    ) -> tuple[Mapping[str, str], float] | None:
        """匹配文本并返回捕获字段与分支具体度。"""
        source = self.transform.clean(text)
        if self.pattern is None:
            return None
        matched = self.pattern.fullmatch(source)
        if matched is None:
            return None
        captures: dict[str, str] = {}
        score = 0.0
        for index, part in enumerate(self.parts):
            if isinstance(part, LiteralText):
                score += len(part.text) * _LOG_ALPHABET
                continue
            if part.name == "_":
                if part.qualifier:
                    score += _classifier_weight(part.qualifier)
                continue
            raw = matched.group(f"t{index}")
            captures[part.name] = part.apply(raw)
            if part.qualifier:
                score += len(raw) * _classifier_weight(part.qualifier)
        if not self.condition.evaluate(captures, file=file):
            return None
        return captures, score

    def render(self, values: Mapping[str, object]) -> str:
        """把字段值组合为文本。"""
        pieces: list[str] = []
        for part in self.parts:
            if isinstance(part, LiteralText):
                pieces.append(part.text)
                continue
            value = part.apply(str(values[part.name]))
            pieces.append(value)
        return self.transform.clean("".join(pieces))


class TemplateCompiler:
    """按用途把模板文本编译为可匹配或可组合的模板。"""

    def __init__(self) -> None:
        self._transforms = TransformCompiler()
        self._conditions = ConditionCompiler()

    def compile(
        self,
        text: str,
        usage: TemplateUsage,
        *,
        transform: str = "",
        condition: str = "",
    ) -> TemplateCompiled:
        """编译模板；parse 生成正则，render 只保留片段。"""
        parts = self._compile_parts(text, usage)
        names = [
            part.name
            for part in parts
            if isinstance(part, TokenCompiled) and part.name != "_"
        ]
        if usage == "parse":
            seen: set[str] = set()
            for name in names:
                if name in seen:
                    raise ValueError(f"重复字段名称：{name}")
                seen.add(name)
        elif any(name == "_" for name in names):
            raise ValueError("忽略词段只能用于 parse 模板")
        compiled_condition = self._conditions.compile(condition)
        return TemplateCompiled(
            text=text,
            parts=parts,
            pattern=self._compile_pattern(parts) if usage == "parse" else None,
            transform=self._transforms.compile(transform),
            condition=compiled_condition,
            fields=frozenset(name for name in names if name != "_"),
        )

    def _compile_parts(
        self,
        text: str,
        usage: TemplateUsage,
    ) -> tuple[TokenCompiled | LiteralText, ...]:
        """扫描花括号、转义和词段。"""
        parts: list[TokenCompiled | LiteralText] = []
        literal: list[str] = []
        index = 0
        while index < len(text):
            char = text[index]
            if char == "\\":
                if index + 1 >= len(text):
                    raise ValueError("模板以转义符 \\ 结尾")
                escaped = text[index + 1]
                if escaped not in "{}\\" and escaped != "/":
                    raise ValueError(f"非法转义序列：\\{escaped}")
                literal.append(escaped)
                index += 2
                continue
            if char == "{":
                if literal:
                    parts.append(LiteralText("".join(literal)))
                    literal = []
                end = text.find("}", index + 1)
                if end < 0:
                    raise ValueError("模板词段缺少闭合花括号")
                parts.append(self._compile_token(text[index + 1 : end], usage))
                index = end + 1
                continue
            if char == "}":
                raise ValueError("模板出现意外的闭合花括号")
            literal.append(char)
            index += 1
        if literal:
            parts.append(LiteralText("".join(literal)))
        return tuple(parts)

    def _compile_token(self, body: str, usage: TemplateUsage) -> TokenCompiled:
        """解析 ``name[=qualifier][:transform]``。"""
        declaration, _, transform = body.partition(":")
        name, _separator, qualifier = declaration.partition("=")
        name = name.strip()
        if not name or (name != "_" and not name.isidentifier()):
            raise ValueError(f"非法词段名称：{name!r}")
        if name == "_" and usage != "parse":
            raise ValueError("忽略词段只能用于 parse 模板")
        if qualifier == "int" and usage == "parse":
            raise ValueError("int 限定符只用于分组词段")
        if qualifier and usage == "parse":
            _classifier_ranges(qualifier)
        if qualifier and usage != "parse" and qualifier not in {"digits", "int"}:
            raise ValueError(f"未知词段限定符：{qualifier!r}")
        return TokenCompiled(
            name=name,
            qualifier=qualifier or None,
            transform=self._transforms.compile(transform),
        )

    @staticmethod
    def _compile_pattern(
        parts: tuple[TokenCompiled | LiteralText, ...],
    ) -> re.Pattern[str]:
        """把 parse 片段拼成完整匹配的正则。"""
        fragments: list[str] = []
        for index, part in enumerate(parts):
            if isinstance(part, LiteralText):
                fragments.append(re.escape(part.text))
                continue
            capture = (
                f"[{_classifier_ranges(part.qualifier)}]+?"
                if part.qualifier
                else r"[\s\S]+?"
            )
            if part.name == "_":
                fragments.append(f"(?:{capture})")
            else:
                fragments.append(f"(?P<t{index}>{capture})")
        return re.compile("".join(fragments))


def _classifier_ranges(qualifier: str) -> str:
    """把斜杠分隔的类别表达式转换为正则字符类内容。"""
    ranges: list[str] = []
    for name in qualifier.split("/"):
        try:
            ranges.append(_CLASSIFIERS[name.strip()])
        except KeyError as exc:
            raise ValueError(f"未知词段限定符：{qualifier!r}") from exc
    return "".join(ranges)


def _classifier_weight(qualifier: str) -> float:
    """返回一个类别字符携带的约束强度。"""
    size = _range_size(_classifier_ranges(qualifier))
    return math.log2(_ALPHABET / size)


def _range_size(ranges: str) -> int:
    """统计合并重叠区间后的码点总数。"""
    intervals: list[tuple[int, int]] = []
    index = 0
    while index < len(ranges):
        start = ord(ranges[index])
        if index + 2 < len(ranges) and ranges[index + 1] == "-":
            end = ord(ranges[index + 2])
            intervals.append((start, end))
            index += 3
        else:
            intervals.append((start, start))
            index += 1
    total = 0
    current_start = current_end = -1
    for start, end in sorted(intervals):
        if current_start < 0:
            current_start, current_end = start, end
        elif start <= current_end + 1:
            current_end = max(current_end, end)
        else:
            total += current_end - current_start + 1
            current_start, current_end = start, end
    if current_start >= 0:
        total += current_end - current_start + 1
    return total
