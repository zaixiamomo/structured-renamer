"""按文档语法分派 YAML 与 JSON 规则编解码。"""

import json

from sr.adapters.legacy.json_codec import JsonCodec
from sr.adapters.legacy.yaml_codec import YamlCodec
from sr.application.protocols import RuleCodec
from sr.core.compilation.rule import Rule


class FormatCodec(RuleCodec):
    """按规则文本语法选择 YAML 或 JSON 编解码。"""

    def __init__(self) -> None:
        """创建两种格式的独立编解码器。"""
        self._yaml = YamlCodec()
        self._json = JsonCodec()

    def decode(self, text: str) -> Rule:
        """解析 JSON 或 YAML 规则文本。

        Args:
            text: 完整规则文档；顶层为 JSON 对象时按 JSON 解析。
        Returns:
            校验后的 Rule。
        Raises:
            TypeError: 输入不是 str。
            ValueError: 两种格式的语法或声明结构不合法。
        """
        if not isinstance(text, str):
            raise TypeError("规则输入必须是 str")
        if text.lstrip().startswith("{"):
            try:
                return self._json.decode(text)
            except json.JSONDecodeError:
                # 兼容 YAML 流式映射；它不是合法 JSON 时交给 YAML。
                pass
        return self._yaml.decode(text)

    def encode(self, value: object) -> str:
        """用 YAML 序列化规则快照。

        Args:
            value: 待编码规则。
        Returns:
            可再次 decode 的 YAML 文档。
        Raises:
            TypeError: 输入不是 Rule。
        """
        return self._yaml.encode(value)
