"""规则文本的声明模型与跨格式转换。"""

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

from sr.core.compilation.policy import FieldPolicy
from sr.core.compilation.rule import Rule
from sr.core.compilation.template import Template, TemplateUsage
from sr.core.compilation.token import Token
from sr.core.compilation.transform import Transform


class _Declaration(BaseModel):
    """所有文本规则声明模型的基类。"""

    model_config = ConfigDict(extra="forbid")


class _Branch(_Declaration):
    """文本格式中的模板分支声明。"""

    template: str
    transform: str | None = None
    condition: str | None = None


class _Transform(_Declaration):
    """文本格式中的默认加工链声明。"""

    parse: str | None = None
    render: str | None = None


class _Group(_Declaration):
    """文本格式中的分组声明。"""

    token: str
    partition: str = "equal"


class _Extension(_Declaration):
    """文本格式中的拓展声明。"""

    name: str
    inputs: dict[str, str] = Field(default_factory=dict)
    outputs: dict[str, str]
    options: dict[str, object] = Field(default_factory=dict)


class _Document(_Declaration):
    """规则文档的顶层声明。"""

    name: str
    transform: _Transform | None = None
    parse: tuple[_Branch, ...]
    render: tuple[_Branch, ...]
    group: tuple[_Group, ...] | None = None
    extensions: tuple[_Extension, ...] = ()
    fields: dict[str, FieldPolicy] | None = None


def parse_document(value: object) -> Rule:
    """把已解析的 YAML 或 JSON 对象转换为 Rule。

    Args:
        value: 解析后的顶层 YAML 映射或 JSON 对象。
    Returns:
        校验后的 Rule。
    Raises:
        pydantic.ValidationError: 声明结构不合法。
    """
    document = _Document.model_validate(value).model_dump()
    # 先把简写字符串规范为 Rule 所需的模型字典。
    if document["transform"] is not None:
        document["transform"] = {
            key: {"text": item}
            for key, item in document["transform"].items()
            if item is not None
        }
    for usage in ("parse", "render"):
        for branch in document[usage]:
            branch["text"] = branch.pop("template")
            if branch["transform"] is not None:
                branch["transform"] = {"text": branch["transform"]}
            if branch["condition"] is not None:
                branch["condition"] = {"text": branch["condition"]}
    return Rule.model_validate(document)


def dump_document(value: Rule) -> dict[str, object]:
    """把 Rule 压缩为两种文本格式共用的声明字典。

    Args:
        value: 待编码规则。
    Returns:
        省略默认值、可直接序列化为 YAML 或 JSON 的字典。
    """
    document: dict[str, object] = {"name": value.name}
    transform = _dump_transform(value.transform)
    if transform:
        document["transform"] = transform
    document["parse"] = [_dump_branch(branch) for branch in value.parse]
    document["render"] = [_dump_branch(branch) for branch in value.render]
    if value.group:
        document["group"] = [
            {
                "token": _dump_token(entry.token),
                **(
                    {"partition": entry.partition.text}
                    if entry.partition.text != "equal"
                    else {}
                ),
            }
            for entry in value.group
        ]
    if value.fields:
        document["fields"] = {
            name: _dump_policy(policy) for name, policy in value.fields.items()
        }
    if value.extensions:
        document["extensions"] = [
            {
                "name": extension.name,
                **({"options": extension.options} if extension.options else {}),
                "inputs": {
                    port: _dump_token(token) for port, token in extension.inputs.items()
                },
                "outputs": {
                    port: _dump_token(token)
                    for port, token in extension.outputs.items()
                },
            }
            for extension in value.extensions
        ]
    return document


def _dump_transform(
    transform: Mapping[TemplateUsage, Transform] | None,
) -> dict[str, str]:
    """压缩默认加工链并省略空文本。"""
    if not transform:
        return {}
    return {
        usage: entry.text
        for usage in ("parse", "render")
        if (entry := transform.get(usage)) is not None and entry.text != ""
    }


def _dump_branch(branch: Template) -> dict[str, object]:
    """把分支压缩为文本格式的简写形式。"""
    document: dict[str, object] = {"template": branch.text}
    if branch.transform is not None:
        document["transform"] = branch.transform.text
    if branch.condition is not None:
        document["condition"] = branch.condition.text
    return document


def _dump_token(token: Token) -> str:
    """把词段还原为 name[=qualifier][:transform] 表达式。"""
    expression = token.name
    if token.qualifier is not None:
        expression += "=" + token.qualifier
    if token.transform.text != "":
        expression += ":" + token.transform.text
    return expression


def _dump_policy(policy: FieldPolicy) -> dict[str, object]:
    """把字段策略压缩为文本格式的简写形式。"""
    document: dict[str, object] = {}
    if policy.allowed:
        document["allowed"] = list(policy.allowed)
    if policy.required:
        document["required"] = list(policy.required)
    if policy.policy != "consensus":
        document["policy"] = policy.policy
    return document
