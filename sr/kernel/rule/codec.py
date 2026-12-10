"""把已解码的规则映射转换为 Rule。"""

from __future__ import annotations

from collections.abc import Mapping

from sr.kernel.rule.group import GroupSpec
from sr.kernel.rule.parse import ParseBranch
from sr.kernel.rule.render import RenderBranch
from sr.kernel.rule.rule import Rule
from sr.kernel.space.binding import PluginBinding, PortBinding
from sr.kernel.space.field import FieldPolicy

_RULE_KEYS = frozenset(
    {"name", "transform", "parse", "render", "group", "plugins", "fields"}
)
_BRANCH_KEYS = frozenset({"template", "transform", "condition"})
_PLUGIN_KEYS = frozenset({"inputs", "outputs", "options", "source"})
_POLICY_KEYS = frozenset({"allowed", "required", "policy"})


def decode_rule(value: object) -> Rule:
    """把 YAML/JSON 解码后的对象转换为 Rule。

    这里只做结构校验，不读取文件、不查询插件清单；插件与端口是否匹配
    由 RuleCompiler 和 GraphBuilder 负责。
    """
    document = _mapping(value, "rule")
    unknown = set(document) - _RULE_KEYS
    if unknown:
        raise ValueError(f"规则包含未知字段：{sorted(unknown)}")
    name = _string(document.get("name"), "name")
    if not name:
        raise ValueError("规则名称不能为空")
    transform = _transform(document.get("transform"))
    parse = tuple(
        _branch(item, "parse") for item in _sequence(document.get("parse"), "parse")
    )
    render = tuple(
        _branch(item, "render") for item in _sequence(document.get("render"), "render")
    )
    group_value = document.get("group", ())
    group_items = (
        (group_value,)
        if isinstance(group_value, Mapping)
        else _sequence(group_value, "group")
    )
    group = tuple(_group(item) for item in group_items)
    plugins_raw = document.get("plugins") or {}
    plugins = tuple(
        _plugin(name, config)
        for name, config in _mapping(plugins_raw, "plugins").items()
    )
    fields = _fields(document.get("fields"))
    return Rule(
        name=name,
        parse=parse,
        render=render,
        transform=transform,
        group=group,
        plugins=plugins,
        fields=fields,
    )


def _branch(value: object, label: str) -> ParseBranch | RenderBranch:
    """解析一条 parse 或 render 分支。"""
    document = _mapping(value, label)
    unknown = set(document) - _BRANCH_KEYS
    if unknown:
        raise ValueError(f"{label} 包含未知字段：{sorted(unknown)}")
    template = _string(document.get("template"), f"{label}.template")
    transform = _optional_string(document.get("transform"), f"{label}.transform")
    condition = _string(document.get("condition", ""), f"{label}.condition")
    if label == "parse":
        return ParseBranch(template, transform, condition)
    return RenderBranch(template, transform, condition)


def _group(value: object) -> GroupSpec:
    """解析一条分组声明。"""
    document = _mapping(value, "group")
    unknown = set(document) - {"token", "partition"}
    if unknown:
        raise ValueError(f"group 包含未知字段：{sorted(unknown)}")
    token = _string(document.get("token"), "group.token")
    partition = _string(document.get("partition", "equal"), "group.partition")
    return GroupSpec(token, partition)


def _plugin(name: str, value: object) -> PluginBinding:
    """解析一个插件命名空间的端口绑定。"""
    document = _mapping(value if value is not None else {}, f"plugins.{name}")
    unknown = set(document) - _PLUGIN_KEYS
    if unknown:
        raise ValueError(f"插件 {name} 包含未知字段：{sorted(unknown)}")
    source = _optional_string(document.get("source"), f"plugins.{name}.source")
    return PluginBinding(
        name=name,
        inputs=_bindings(document.get("inputs"), f"plugins.{name}.inputs"),
        outputs=_bindings(document.get("outputs"), f"plugins.{name}.outputs"),
        options=_mapping(
            document.get("options") or {},
            f"plugins.{name}.options",
        ),
        source=source or "",
    )


def _bindings(value: object, label: str) -> tuple[PortBinding, ...]:
    """解析端口绑定，支持同名列表和异名映射。"""
    if value is None:
        return ()
    if isinstance(value, (list, tuple)):
        return tuple(_binding(item, item, label) for item in value)
    if isinstance(value, Mapping):
        return tuple(_binding(port, field, label) for port, field in value.items())
    raise TypeError(f"{label} 必须是列表或对象")


def _binding(port: object, field: object, label: str) -> PortBinding:
    """把端口和 ``field[:transform]`` 表达式拆成绑定。"""
    name = _string(port, label)
    expression = _string(field, label)
    field_name, separator, transform = expression.partition(":")
    return PortBinding(
        port=name,
        field=field_name,
        transform=transform if separator else "",
    )


def _transform(value: object) -> Mapping[str, str]:
    """解析顶层 parse/render 默认加工链。"""
    if value is None:
        return {}
    document = _mapping(value, "transform")
    unknown = set(document) - {"parse", "render"}
    if unknown:
        raise ValueError(f"transform 包含未知字段：{sorted(unknown)}")
    return {key: _string(item, f"transform.{key}") for key, item in document.items()}


def _fields(value: object) -> Mapping[str, FieldPolicy]:
    """解析可选的字段策略覆盖。"""
    if value is None:
        return {}
    document = _mapping(value, "fields")
    fields: dict[str, FieldPolicy] = {}
    for name, raw in document.items():
        policy = _mapping(raw, f"fields.{name}")
        unknown = set(policy) - _POLICY_KEYS
        if unknown:
            raise ValueError(f"字段 {name} 包含未知策略：{sorted(unknown)}")
        allowed = _strings(
            policy.get("allowed", ()),
            f"fields.{name}.allowed",
        )
        required = _strings(
            policy.get("required", ()),
            f"fields.{name}.required",
        )
        if allowed and not set(required) <= set(allowed):
            raise ValueError(f"字段 {name} 的 required 必须是 allowed 的子集")
        policy_name = _string(
            policy.get("policy", "consensus"),
            f"fields.{name}.policy",
        )
        if policy_name != "consensus":
            raise ValueError(f"字段 {name} 暂不支持策略：{policy_name}")
        fields[name] = FieldPolicy(
            allowed=allowed,
            required=required,
            policy=policy_name,
        )
    return fields


def _mapping(value: object, label: str) -> Mapping[str, object]:
    """要求对象是字符串键映射。"""
    if not isinstance(value, Mapping):
        raise TypeError(f"{label} 必须是对象")
    if any(not isinstance(key, str) for key in value):
        raise ValueError(f"{label} 的键必须是字符串")
    return value


def _sequence(value: object, label: str) -> tuple[object, ...]:
    """要求非字符串序列。"""
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise TypeError(f"{label} 必须是数组")
    return tuple(value)


def _string(value: object, label: str) -> str:
    """要求字符串。"""
    if not isinstance(value, str):
        raise TypeError(f"{label} 必须是字符串")
    return value


def _optional_string(value: object, label: str) -> str | None:
    """要求可空字符串。"""
    if value is None:
        return None
    return _string(value, label)


def _strings(value: object, label: str) -> tuple[str, ...]:
    """要求字符串数组。"""
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise TypeError(f"{label} 必须是字符串数组")
    return tuple(_string(item, label) for item in value)
