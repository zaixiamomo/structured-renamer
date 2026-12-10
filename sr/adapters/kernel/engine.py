"""新内核的规则引擎适配器。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from sr.application.fact import Fact
from sr.application.gap import Gap, gap_key
from sr.application.protocols import RuleCodec
from sr.kernel.execution.engine import Engine, RunRequest
from sr.kernel.execution.result import FileOutcome, FileStatus
from sr.kernel.rule.rule import Rule
from sr.model.evaluation import (
    Blocked,
    Evaluation,
    Failed,
    Produced,
    Skipped,
    Unmatched,
)


class KernelEngine:
    """用新内核规则编译、接线和求值的引擎适配器。"""

    def __init__(self, codec: RuleCodec, engine: Engine) -> None:
        """保存新内核编解码器与已装配的引擎。"""
        self._codec = codec
        self._engine = engine

    @property
    def name(self) -> str:
        """返回新内核的状态标记。"""
        return "kernel"

    def evaluate(
        self,
        rule_text: str,
        paths: tuple[Path, ...],
        *,
        facts: tuple[Fact, ...] = (),
    ) -> Mapping[Path, Evaluation]:
        """解析规则并运行新内核，转换逐文件观测。"""
        rule = self._codec.decode(rule_text)
        if not isinstance(rule, Rule):
            raise TypeError("新内核规则编解码器必须返回 sr.kernel.rule.rule.Rule")
        result = self._engine.run(
            RunRequest(
                rule=rule,
                files=paths,
                facts=facts,
            )
        )
        return {
            path: _evaluation(outcome, policies=rule.fields)
            for path, outcome in result.files.items()
        }


def _evaluation(
    outcome: FileOutcome,
    *,
    policies: Mapping[str, object],
) -> Evaluation:
    """把新内核的单文件结果转换为应用层观测。"""
    # 旧内核把没有字段策略的来源失败视为文件失败，而不是可补证的阻断。
    hard_failed = next(
        (
            gap
            for gap in outcome.gaps
            if gap.code == "failed" and gap.field not in policies
        ),
        None,
    )
    if hard_failed is not None:
        return Failed(f"{hard_failed.field}：{hard_failed.reason or '来源失败'}")
    gaps = tuple(_normalize_gap(gap) for gap in outcome.gaps)
    if outcome.status is FileStatus.PLANNED:
        if outcome.body is None:
            return Failed("引擎未返回名称主体")
        return Produced(stem=outcome.body, gaps=gaps)
    if outcome.status is FileStatus.UNMATCHED:
        return Unmatched(outcome.error or "未匹配任何规则")
    if outcome.status is FileStatus.BLOCKED:
        return Blocked(gaps=gaps, message=outcome.error)
    if outcome.status is FileStatus.FAILED:
        return Failed(outcome.error or "规则执行失败")
    return Skipped(outcome.error)


def _normalize_gap(gap: Gap) -> Gap:
    """把新内核的分支歧义归到规则级字段，保持用户可见语义一致。"""
    if gap.field == "parse" and gap.code == "ambiguous":
        return replace(
            gap,
            field="rule",
            scope="matching",
            key=gap_key(scope="matching", field="rule", code=gap.code),
        )
    return gap
