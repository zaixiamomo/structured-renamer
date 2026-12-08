"""单字段来源事实的判定。"""

from dataclasses import dataclass
from enum import Enum

from sr.core.resolution.fact import Fact, Observation


class DecisionStatus(str, Enum):
    """单字段判定的状态。"""

    ACCEPTED = "accepted"
    CONFLICT = "conflict"
    INSUFFICIENT = "insufficient"

    __str__ = str.__str__
    __format__ = str.__format__


@dataclass(frozen=True, slots=True)
class Decision:
    """一个主体在一个字段上的判定结果。"""

    subject: str
    field: str
    value: str | None
    status: DecisionStatus
    code: str = ""
    reason: str = ""

    def __post_init__(self) -> None:
        """校验判定值与状态一致。"""
        if self.status == DecisionStatus.ACCEPTED and self.value is None:
            raise ValueError("accepted 判定必须有值")
        if self.status != DecisionStatus.ACCEPTED and self.value is not None:
            raise ValueError("未接受判定不能带值")


def decide(
    *,
    subject: str,
    field: str,
    observation: Observation,
    allowed: tuple[str, ...] = (),
    required: tuple[str, ...] = (),
) -> Decision:
    """按允许来源与必要来源判定单个字段。

    只使用 subject 与 field 都匹配的事实，不读取磁盘，也不修改输入。
    允许来源为空表示不限制来源；必要来源缺失或失败时返回 insufficient。

    Args:
        subject: 判定对象，通常是文件路径。
        field: 判定字段。
        observation: 该字段的事实与来源终态。
        allowed: 允许提供该字段的来源；空元组表示全部允许。
        required: 判定前必须出现的来源。
    Returns:
        一个 Decision；conflict 与 insufficient 的 value 为 None。
    """
    eligible = tuple(
        fact
        for fact in observation.facts
        if fact.subject == subject
        and fact.field == field
        and (not allowed or fact.source in allowed or fact.source == "human")
    )
    human = tuple(fact for fact in eligible if fact.source == "human")
    if human:
        values = {fact.value for fact in human}
        if len(values) == 1:
            return Decision(
                subject=subject,
                field=field,
                value=next(iter(values)),
                status=DecisionStatus.ACCEPTED,
                reason="人工确认",
            )
        pairs = ", ".join(
            f"{fact.source}={fact.value}" for fact in sorted(human, key=_fact_order)
        )
        return Decision(
            subject=subject,
            field=field,
            value=None,
            status=DecisionStatus.CONFLICT,
            code="conflict",
            reason=f"人工确认冲突：{pairs}",
        )

    missing = _missing_sources(
        subject=subject,
        field=field,
        observation=observation,
        eligible=eligible,
        required=required,
    )
    if missing:
        failed = sorted(source for source, status in missing if status == "failed")
        if failed:
            reason = f"必要来源失败：{', '.join(failed)}"
            code = "failed"
        else:
            names = sorted(source for source, _status in missing)
            reason = f"缺少必要来源：{', '.join(names)}"
            code = "missing"
        return Decision(
            subject=subject,
            field=field,
            value=None,
            status=DecisionStatus.INSUFFICIENT,
            code=code,
            reason=reason,
        )

    values = {fact.value for fact in eligible}
    if not values:
        return Decision(
            subject=subject,
            field=field,
            value=None,
            status=DecisionStatus.INSUFFICIENT,
            code="insufficient",
            reason="没有可用事实",
        )
    if len(values) == 1:
        return Decision(
            subject=subject,
            field=field,
            value=next(iter(values)),
            status=DecisionStatus.ACCEPTED,
            reason="允许来源一致",
        )
    pairs = ", ".join(
        f"{fact.source}={fact.value}" for fact in sorted(eligible, key=_fact_order)
    )
    return Decision(
        subject=subject,
        field=field,
        value=None,
        status=DecisionStatus.CONFLICT,
        code="conflict",
        reason=f"来源冲突：{pairs}",
    )


def _missing_sources(
    *,
    subject: str,
    field: str,
    observation: Observation,
    eligible: tuple[Fact, ...],
    required: tuple[str, ...],
) -> list[tuple[str, str]]:
    """返回缺失或失败的必要来源。"""
    sources = {fact.source for fact in eligible}
    failed = {
        outcome.source
        for outcome in observation.outcomes
        if outcome.subject == subject
        and outcome.field == field
        and outcome.status == "failed"
    }
    missing: list[tuple[str, str]] = []
    for source in required:
        if source in sources:
            continue
        missing.append((source, "failed" if source in failed else "missing"))
    return missing


def _fact_order(fact: Fact) -> tuple[str, str]:
    """返回事实的稳定展示顺序。"""
    return fact.source, fact.value
