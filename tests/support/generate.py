"""从模板文法生成合法名称，不调用被测编译和渲染。"""

import random
from dataclasses import dataclass

_DEFAULT_VALUES: dict[str | None, tuple[str, ...]] = {
    None: ("Alpha", "SampleA", "show", "Beta", "Long Title", "x"),
    "digits": ("0", "1", "01", "12", "007", "9999"),
    "en": ("Alpha", "Beta", "Zed", "a", "ABC"),
    "cn": ("样品", "标题", "第一集", "测试"),
    "en/digits": ("A1", "b2", "X9", "Z0"),
}


@dataclass(frozen=True)
class Literal:
    """文法中的字面量片段。"""

    text: str


@dataclass(frozen=True)
class Field:
    """文法中的字段片段。"""

    name: str
    kind: str | None = None
    transform: str = ""
    values: tuple[str, ...] = ()


Part = Literal | Field


def template_text(parts: tuple[Part, ...]) -> str:
    """按文法片段拼出规则模板文本。"""
    pieces: list[str] = []
    for part in parts:
        if isinstance(part, Literal):
            pieces.append(part.text)
            continue
        expression = part.name
        if part.kind is not None:
            expression += "=" + part.kind
        if part.transform:
            expression += ":" + part.transform
        pieces.append("{" + expression + "}")
    return "".join(pieces)


def generate_fields(parts: tuple[Part, ...], rng: random.Random) -> dict[str, str]:
    """按字段类别生成不与字面量冲突的原始值。"""
    literals = tuple(
        part.text for part in parts if isinstance(part, Literal) and part.text
    )
    fields: dict[str, str] = {}
    for part in parts:
        if not isinstance(part, Field):
            continue
        candidates = part.values or _DEFAULT_VALUES[part.kind]
        usable = tuple(
            value
            for value in candidates
            if not any(literal in value for literal in literals)
        )
        if not usable:
            raise ValueError(f"字段 {part.name} 没有可用的生成值")
        fields[part.name] = rng.choice(usable)
    return fields


def render_text(parts: tuple[Part, ...], fields: dict[str, str]) -> str:
    """按文法独立拼接名称，不经过 sr 的模板或正则。"""
    return "".join(
        part.text if isinstance(part, Literal) else fields[part.name] for part in parts
    )
