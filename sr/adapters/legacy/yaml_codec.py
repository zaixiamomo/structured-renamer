"""YAML 规则编解码。"""

import yaml

from sr.adapters.documents import load_document
from sr.adapters.legacy.declaration import dump_document, parse_document
from sr.application.protocols import RuleCodec
from sr.core.compilation.rule import Rule


class YamlCodec(RuleCodec):
    """在 Rule 与 YAML 文本之间转换。"""

    def decode(self, text: str) -> Rule:
        """解析 YAML 规则文本。

        Args:
            text: 完整 YAML 文档。
        Returns:
            校验后的 Rule。
        Raises:
            TypeError: 输入不是 str。
            yaml.YAMLError: YAML 语法或受限特性错误。
            pydantic.ValidationError: 声明结构不合法。
        """
        return parse_document(load_document(text))

    def encode(self, value: object) -> str:
        """把 Rule 序列化为 YAML 文本。

        Args:
            value: 待编码规则。
        Returns:
            使用块样式、保留 Unicode 的 YAML 文档。
        Raises:
            TypeError: 输入不是 Rule。
        """
        if not isinstance(value, Rule):
            raise TypeError("YAML 编码对象必须是 Rule")
        return yaml.safe_dump(
            dump_document(value),
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
            width=2**31 - 1,
        )
