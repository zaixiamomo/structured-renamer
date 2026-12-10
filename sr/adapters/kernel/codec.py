"""新内核规则文本编解码。"""

from collections.abc import Mapping
from dataclasses import asdict

import yaml

from sr.adapters.documents import load_document
from sr.application.protocols import RuleCodec
from sr.kernel.rule.codec import decode_rule
from sr.kernel.rule.rule import Rule
from sr.kernel.space.binding import PluginBinding, PortBinding
from sr.kernel.space.field import FieldPolicy


class KernelCodec(RuleCodec):
    """在新内核 Rule 与 YAML/JSON 文本之间转换。"""

    def decode(self, text: str) -> Rule:
        """解析规则文本，兼容旧 extensions 并返回新内核 Rule。

        Args:
            text: 完整 YAML 或 JSON 文档。
        Returns:
            新内核 Rule。
        Raises:
            TypeError: 输入不是 str 或规则结构类型不符。
            ValueError: 规则语法或 extensions 结构非法。
            yaml.YAMLError: YAML 语法或受限特性错误。
        """
        document = load_document(text)
        if isinstance(document, Mapping) and "extensions" in document:
            document = _convert_extensions(document)
        rule = decode_rule(document)
        self._validate(rule)
        return rule

    def encode(self, value: object) -> str:
        """把新内核 Rule 压缩为 YAML 文本。

        Args:
            value: 待编码规则。
        Returns:
            只包含当前接入阶段支持段落的 YAML 文档。
        Raises:
            TypeError: 输入不是新内核 Rule。
            ValueError: 规则包含当前不支持的段落。
        """
        self._validate(value)
        document = {
            "name": value.name,
            "parse": [asdict(branch) for branch in value.parse],
            "render": [asdict(branch) for branch in value.render],
            "transform": dict(value.transform),
        }
        if value.group:
            document["group"] = [
                {
                    "token": spec.token,
                    **(
                        {"partition": spec.partitioner}
                        if spec.partitioner != "equal"
                        else {}
                    ),
                }
                for spec in value.group
            ]
        if value.plugins:
            document["plugins"] = {
                binding.name: {
                    **_plugin_source(binding),
                    "inputs": {
                        item.port: _port_expression(item) for item in binding.inputs
                    },
                    "outputs": {
                        item.port: _port_expression(item) for item in binding.outputs
                    },
                    "options": _plain(binding.options),
                }
                for binding in value.plugins
            }
        if value.fields:
            document["fields"] = {
                name: _policy_document(policy) for name, policy in value.fields.items()
            }
        return yaml.safe_dump(document, allow_unicode=True, sort_keys=False)

    def _validate(self, rule: Rule) -> None:
        """校验编码对象是新内核规则。"""
        if not isinstance(rule, Rule):
            raise TypeError("新内核规则必须是 sr.kernel.rule.rule.Rule")


def _policy_document(policy: FieldPolicy) -> dict[str, object]:
    """把字段策略压缩为文本格式的简写形式。"""
    document: dict[str, object] = {}
    if policy.allowed:
        document["allowed"] = list(policy.allowed)
    if policy.required:
        document["required"] = list(policy.required)
    if policy.policy != "consensus":
        document["policy"] = policy.policy
    return document


def _plain(value: object) -> object:
    """把冻结映射和元组还原为可序列化容器。"""
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _port_expression(binding: PortBinding) -> str:
    """把端口绑定还原为 ``field[:transform]``。"""
    return (
        f"{binding.field}:{binding.transform}" if binding.transform else binding.field
    )


def _plugin_source(binding: PluginBinding) -> dict[str, object]:
    """仅在别名与旧插件名不同时保存来源。"""
    return (
        {"source": binding.source}
        if binding.source and binding.source != binding.name
        else {}
    )


def _convert_extensions(document: Mapping[str, object]) -> dict[str, object]:
    """把旧 extensions 列表转换为新内核 plugins 映射。"""
    result = dict(document)
    extensions = result.pop("extensions")
    if not isinstance(extensions, (list, tuple)):
        raise TypeError("extensions 必须是数组")
    plugins = result.get("plugins") or {}
    if not isinstance(plugins, Mapping):
        raise TypeError("plugins 必须是对象")
    merged: dict[str, object] = dict(plugins)
    used = set(merged)
    for item in extensions:
        if not isinstance(item, Mapping):
            raise TypeError("extensions 的每一项必须是对象")
        unknown = set(item) - {"name", "inputs", "outputs", "options"}
        if unknown:
            raise ValueError(f"extension 包含未知字段：{sorted(unknown)}")
        base = item.get("name")
        if not isinstance(base, str) or not base:
            raise ValueError("extension.name 必须是非空字符串")
        alias = _alias(base, used)
        used.add(alias)
        merged[alias] = {
            "inputs": item.get("inputs") or {},
            "outputs": item.get("outputs") or {},
            "options": item.get("options") or {},
            "source": base,
        }
    result["plugins"] = merged
    return result


def _alias(name: str, used: set[str]) -> str:
    """为重复的旧插件名生成不冲突的实例别名。"""
    if name not in used:
        return name
    index = 2
    while f"{name}#{index}" in used:
        index += 1
    return f"{name}#{index}"
