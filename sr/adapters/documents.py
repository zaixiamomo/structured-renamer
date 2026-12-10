"""受限的 YAML/JSON 文档加载；不涉及规则语义。"""

import yaml
from yaml.composer import ComposerError
from yaml.constructor import ConstructorError
from yaml.events import AliasEvent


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


def load_document(text: str) -> object:
    """按受限加载器解析 YAML 或 JSON 文档。

    Args:
        text: 完整文档文本。
    Returns:
        已解析的顶层对象，尚未做结构校验。
    Raises:
        TypeError: 输入不是 str。
        yaml.YAMLError: YAML 语法或受限特性错误。
    """
    if not isinstance(text, str):
        raise TypeError("文档输入必须是 str")
    return yaml.load(text, Loader=_Loader)
