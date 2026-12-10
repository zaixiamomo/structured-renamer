"""字段级事实决策。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from sr.kernel.resolution.fact import Fact, Observation
from sr.kernel.space.field import FieldPolicy


class DecisionStatus(str, Enum):
    """一个字段的决策状态。"""

    ACCEPTED = "accepted"
    CONFLICT = "conflict"
    INSUFFICIENT = "insufficient"


@dataclass(frozen=True, slots=True)
class Decision:
    """一个主体在一个字段上的判定结果。"""

    subject: str
    field: str
    value: object | None
    status: DecisionStatus
    code: str = ""
    reason: str = ""
    facts: tuple[Fact, ...] = ()


def decide(
    *,
    subject: str,
    field: str,
    observation: Observation,
    policy: FieldPolicy | None = None,
) -> Decision:
    """按默认共识策略判定一个字段。"""
    allowed = () if policy is None else policy.allowed
    required = () if policy is None else policy.required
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
                facts=eligible,
            )
        return Decision(
            subject=subject,
            field=field,
            value=None,
            status=DecisionStatus.CONFLICT,
            code="conflict",
            reason=f"人工确认冲突：{_format_facts(human)}",
            facts=eligible,
        )

    missing = _missing_sources(
        subject=subject,
        field=field,
        observation=observation,
        sources={fact.source for fact in eligible},
        required=required,
    )
    if missing:
        failed = sorted(source for source, status in missing if status == "failed")
        if failed:
            return Decision(
                subject=subject,
                field=field,
                value=None,
                status=DecisionStatus.INSUFFICIENT,
                code="failed",
                reason=f"必要来源失败：{', '.join(failed)}",
                facts=eligible,
            )
        names = sorted(source for source, _status in missing)
        return Decision(
            subject=subject,
            field=field,
            value=None,
            status=DecisionStatus.INSUFFICIENT,
            code="missing",
            reason=f"缺少必要来源：{', '.join(names)}",
            facts=eligible,
        )

    values = {fact.value for fact in eligible}
    if not values:
        invalid = sorted(
            outcome.source
            for outcome in observation.outcomes
            if outcome.subject == subject
            and outcome.field == field
            and outcome.status == "invalid"
        )
        if invalid:
            return Decision(
                subject=subject,
                field=field,
                value=None,
                status=DecisionStatus.INSUFFICIENT,
                code="invalid",
                reason=f"验证失败：{', '.join(invalid)}",
                facts=eligible,
            )
        failed = sorted(
            outcome.source
            for outcome in observation.outcomes
            if outcome.subject == subject
            and outcome.field == field
            and outcome.status == "failed"
        )
        if failed:
            return Decision(
                subject=subject,
                field=field,
                value=None,
                status=DecisionStatus.INSUFFICIENT,
                code="failed",
                reason=f"来源失败：{', '.join(failed)}",
                facts=eligible,
            )
        return Decision(
            subject=subject,
            field=field,
            value=None,
            status=DecisionStatus.INSUFFICIENT,
            code="missing",
            reason="没有可用事实",
            facts=eligible,
        )
    if len(values) == 1:
        return Decision(
            subject=subject,
            field=field,
            value=next(iter(values)),
            status=DecisionStatus.ACCEPTED,
            reason="来源一致",
            facts=eligible,
        )
    return Decision(
        subject=subject,
        field=field,
        value=None,
        status=DecisionStatus.CONFLICT,
        code="conflict",
        reason=f"来源冲突：{_format_facts(eligible)}",
        facts=eligible,
    )


def _missing_sources(
    *,
    subject: str,
    field: str,
    observation: Observation,
    sources: set[str],
    required: tuple[str, ...],
) -> list[tuple[str, str]]:
    """返回缺失或失败的必要来源。"""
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


def _format_facts(facts: tuple[Fact, ...]) -> str:
    """按来源和值输出稳定的事实描述。"""
    return ", ".join(
        f"{fact.source}={fact.value}"
        for fact in sorted(facts, key=lambda fact: (fact.source, str(fact.value)))
    )
