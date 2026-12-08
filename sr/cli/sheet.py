"""任务决策表的文本渲染与解析。"""

import json
from collections.abc import Mapping

import yaml

from sr.application.answer import Answer
from sr.application.batch import Batch

_STATUS_LABELS = {
    "planned": "待执行",
    "partial": "部分完成",
    "applied": "已执行",
    "undone": "已撤销",
    "running": "未完成",
}


class SheetError(ValueError):
    """决策表内容不合法。"""


class _Loader(yaml.SafeLoader):
    """拒绝重复键的决策表加载器。"""

    def construct_mapping(self, node, deep=False):
        """拒绝重复的文件或字段键。"""
        keys: set[str] = set()
        for key_node, _ in node.value:
            key = key_node.value
            if not isinstance(key, str):
                raise SheetError("决策表的键必须是字符串")
            if key in keys:
                raise SheetError(f"重复的文件或字段：{key}")
            keys.add(key)
        return super().construct_mapping(node, deep=deep)


def format_sheet(batch: Batch) -> str:
    """把任务中待决策和已有决策渲染为可编辑 YAML。

    Args:
        batch: 待编辑任务。
    Returns:
        带说明注释的决策表；没有内容时返回空表说明。
    Raises:
        ValueError: 任务成员包含无法表示的字段。
    """
    answers = {(answer.subject, answer.field): answer.value for answer in batch.answers}
    lines = [
        f"# 任务 {batch.short_id}（{_STATUS_LABELS.get(batch.status, batch.status)}）",
        "# 只填写冒号后的值；留空表示暂不处理。",
        f"# 保存退出后运行：sr apply {batch.short_id}",
        "",
    ]
    written = False
    for change in batch.changes:
        if change.applied:
            continue
        subject = str(change.source)
        fields = list(dict.fromkeys(gap.field for gap in change.gaps))
        fields.extend(
            field
            for field in dict.fromkeys(
                answer.field for answer in batch.answers if answer.subject == subject
            )
            if field not in fields
        )
        if not fields:
            continue
        written = True
        lines.append(f"{json.dumps(subject, ensure_ascii=False)}:")
        for field in fields:
            reasons = [
                _one_line(gap.reason or gap.code)
                for gap in change.gaps
                if gap.field == field
            ]
            if reasons:
                lines.append(f"  # {'；'.join(reasons)}")
            value = answers.get((subject, field), "")
            lines.append(f"  {field}: {json.dumps(value, ensure_ascii=False)}")
        lines.append("")
    if not written:
        lines.append("# 没有待决策项。")
    return "\n".join(lines).rstrip() + "\n"


def parse_sheet(text: str, batch: Batch) -> tuple[Answer, ...]:
    """解析决策表并校验文件、字段和值。

    Args:
        text: 决策表 YAML 文本。
        batch: 决策表所属任务。
    Returns:
        非空值对应的人工决策；空值表示清除该项。
    Raises:
        SheetError: YAML 结构、文件、字段或值不合法。
    """
    try:
        document = yaml.load(text, Loader=_Loader)
    except yaml.YAMLError as exc:
        raise SheetError(f"YAML 语法错误：{exc}") from exc
    if document is None:
        return ()
    if not isinstance(document, dict):
        raise SheetError("决策表顶层必须是 文件 → 字段 → 值 的映射")

    valid = _valid_fields(batch)
    answers: list[Answer] = []
    for subject, fields in document.items():
        if not isinstance(subject, str) or subject not in valid:
            raise SheetError(f"文件不在当前任务的待决策范围内：{subject!r}")
        if not isinstance(fields, dict):
            raise SheetError(f"文件的决策必须是字段映射：{subject}")
        for field, value in fields.items():
            if not isinstance(field, str) or field not in valid[subject]:
                raise SheetError(
                    f"字段不在当前任务的待决策项中：{subject} 的 {field!r}"
                )
            if value is None:
                value = ""
            if not isinstance(value, str):
                raise SheetError(f"决策值必须是字符串：{subject} 的 {field}")
            if not value:
                continue
            try:
                answers.append(Answer(subject=subject, field=field, value=value))
            except ValueError as exc:
                raise SheetError(str(exc)) from exc
    return tuple(answers)


def _valid_fields(batch: Batch) -> Mapping[str, set[str]]:
    """返回每个未执行文件当前允许决策的字段。"""
    valid: dict[str, set[str]] = {}
    for change in batch.changes:
        if change.applied:
            continue
        subject = str(change.source)
        fields = {gap.field for gap in change.gaps}
        fields.update(
            answer.field for answer in batch.answers if answer.subject == subject
        )
        if fields:
            valid[subject] = fields
    return valid


def _one_line(text: str) -> str:
    """把原因压成一行用于注释。"""
    return " ".join(text.split())
