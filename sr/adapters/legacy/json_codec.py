"""JSON 规则编解码。"""

import json

from sr.adapters.legacy.declaration import dump_document, parse_document
from sr.application.protocols import RuleCodec
from sr.core.compilation.rule import Rule


class JsonCodec(RuleCodec):
    """在 Rule 与 JSON 文本之间转换。"""

    def decode(self, text: str) -> Rule:
        """解析 JSON 规则文本。

        Args:
            text: 完整 JSON 对象。
        Returns:
            校验后的 Rule。
        Raises:
            TypeError: 输入不是 str，或顶层不是对象。
            ValueError: JSON 语法错误、重复键、非有限常量或声明结构不合法。
        """
        if not isinstance(text, str):
            raise TypeError("JSON 输入必须是 str")
        document = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
        if not isinstance(document, dict):
            raise TypeError("JSON 规则顶层必须是对象")
        return parse_document(document)

    def encode(self, value: object) -> str:
        """把 Rule 序列化为 JSON 文本。

        Args:
            value: 待编码规则。
        Returns:
            两空格缩进、保留 Unicode 的 JSON 文档。
        Raises:
            TypeError: 输入不是 Rule。
        """
        if not isinstance(value, Rule):
            raise TypeError("JSON 编码对象必须是 Rule")
        return json.dumps(
            dump_document(value),
            ensure_ascii=False,
            indent=2,
        )


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """拒绝重复的 JSON 键。"""
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"重复键：{key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> object:
    """拒绝 JSON 标准之外的 NaN 与 Infinity。"""
    raise ValueError(f"JSON 不支持常量 {value}")
