"""YAML 规则编解码。"""

import yaml
from yaml.composer import ComposerError
from yaml.constructor import ConstructorError
from yaml.events import AliasEvent

from sr.adapters.rules.declaration import dump_document, parse_document
from sr.application.protocols import RuleCodec
from sr.core.compilation.rule import Rule


class _Loader(yaml.SafeLoader):
    """禁止 YAML 锚点、别名、显式标签和重复键的加载器。"""

    def compose_node(self, parent, index):
        """拒绝可能造成展开或注入的 YAML 节点特性。

        Args:
            parent: PyYAML 提供的父节点。
            index: 节点在父容器中的位置。
        Returns:
            由 SafeLoader 构造的节点。
        Raises:
            ComposerError: 节点使用锚点、别名或显式标签。
        """
        event = self.peek_event()
        if (
            isinstance(event, AliasEvent)
            or getattr(event, "anchor", None) is not None
            or getattr(event, "tag", None) is not None
        ):
            raise ComposerError(
                None, None, "不支持锚点、别名或显式标签", event.start_mark
            )
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        """要求映射键为唯一字符串。

        Args:
            node: 待构造的 YAML 映射节点。
            deep: 是否立即构造嵌套对象。
        Returns:
            由 SafeLoader 构造的映射。
        Raises:
            ConstructorError: 键不是字符串、使用合并键或出现重复键。
        """
        keys: set[str] = set()
        for key_node, _ in node.value:
            if key_node.tag != "tag:yaml.org,2002:str":
                raise ConstructorError(
                    None, None, "映射键必须是字符串，不支持合并键", key_node.start_mark
                )
            key = key_node.value
            if key in keys:
                raise ConstructorError(
                    None, None, f"重复键：{key}", key_node.start_mark
                )
            keys.add(key)
        return super().construct_mapping(node, deep=deep)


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
        if not isinstance(text, str):
            raise TypeError("YAML 输入必须是 str")
        return parse_document(yaml.load(text, Loader=_Loader))

    def encode(self, value: Rule) -> str:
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
