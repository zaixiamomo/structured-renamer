"""未解决问题的构造、标识与聚合。"""

import hashlib
import json
from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class Gap:
    """一个需要补证或需要选择才能继续的问题。"""

    subject: str
    field: str
    scope: str
    key: str
    code: str
    reason: str = ""
    blocks: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """冻结被阻塞对象。"""
        object.__setattr__(self, "blocks", tuple(self.blocks))


def gap_key(*, scope: str, field: str, code: str) -> str:
    """返回未解决问题的稳定标识。"""
    return _digest("gap", scope, field, code)


def make_gap(
    *,
    subject: str,
    field: str,
    code: str,
    scope: str = "",
    reason: str = "",
    blocks: tuple[str, ...] = (),
) -> Gap:
    """构造一个带稳定 key 与影响面的 Gap。

    Args:
        subject: 问题主体，通常是文件路径。
        field: 出问题的字段。
        code: 未解决原因，例如 missing、failed 或 conflict。
        scope: 问题聚合范围，缺省使用 subject。
        reason: 可读原因。
        blocks: 被阻塞的对象，缺省阻塞主体。
    Returns:
        一个 Gap。
    """
    resolved_scope = scope or subject
    return Gap(
        subject=subject,
        field=field,
        scope=resolved_scope,
        key=gap_key(scope=resolved_scope, field=field, code=code),
        code=code,
        reason=reason,
        blocks=tuple(blocks) if blocks else (subject,),
    )


def aggregate_gaps(gaps: tuple[Gap, ...]) -> tuple[Gap, ...]:
    """按稳定 key 合并 Gap 并合并被阻塞对象。

    Args:
        gaps: 待合并的问题。
    Returns:
        合并并按 key 排序后的 Gap 元组。
    """
    merged: dict[str, Gap] = {}
    for gap in gaps:
        previous = merged.get(gap.key)
        if previous is None:
            merged[gap.key] = gap
            continue
        merged[gap.key] = replace(
            previous,
            reason=previous.reason or gap.reason,
            blocks=tuple(sorted(set(previous.blocks) | set(gap.blocks))),
        )
    return tuple(merged[key] for key in sorted(merged))


def _digest(*parts: object) -> str:
    """按 JSON 规范形式生成稳定的 SHA-256 摘要。"""
    payload = json.dumps(
        parts,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
