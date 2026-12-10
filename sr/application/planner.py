"""扫描目录并按规则文本生成或重算改名任务。"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sr.application.answer import Answer
from sr.application.batch import Batch, derive_status
from sr.application.change import Change
from sr.application.policy import require_all_planned, to_change
from sr.application.protocols import FileSystem, RuleEngine
from sr.model.evaluation import Failed


class Planner:
    """扫描目录、运行规则引擎并生成任务成员。"""

    def __init__(
        self,
        filesystem: FileSystem,
        engine: RuleEngine,
        *,
        strict: bool = False,
    ) -> None:
        """保存文件系统端口、规则引擎和是否拒绝部分成功。

        Args:
            filesystem: 文件系统端口。
            engine: 规则引擎。
            strict: 为真时任一文件非成功都会中止计划，不保存部分结果。
        """
        self._filesystem = filesystem
        self._engine = engine
        self._strict = strict

    @property
    def engine_name(self) -> str:
        """返回当前规划器使用的规则内核标记。"""
        return self._engine.name

    def plan(
        self,
        directory: Path,
        rule_text: str,
        *,
        rule_path: Path | None,
        excluded: tuple[Path, ...] = (),
    ) -> Batch:
        """扫描目录并生成 planned 任务。

        Args:
            directory: 待处理目录。
            rule_text: 规则原文，由具体引擎解释。
            rule_path: 规则文件路径；通过 API 传入规则对象时可为 None。
            excluded: 需要从扫描结果排除的文件。
        Returns:
            包含全部扫描文件与逐项错误的 planned 任务。
        Raises:
            OSError: 扫描目录失败。
            ValueError: 规则解析或编译失败。
        """
        paths = self._filesystem.scan(directory, excluded)
        changes = self._changes(paths, rule_text, answers=(), fallback={})
        if self._strict:
            require_all_planned(changes)
        return Batch(
            id=uuid4().hex,
            dir=directory,
            direction="forward",
            status="planned",
            updated=self._now(),
            changes=changes,
            rule_path=rule_path,
            rule_text=rule_text,
            rule_engine=self._engine.name,
        )

    def replan(
        self,
        batch: Batch,
        rule_text: str,
        *,
        answers: tuple[Answer, ...],
    ) -> Batch:
        """用新的人工决策重算尚未执行的成员。

        Args:
            batch: 当前任务；已执行成员保持不变。
            rule_text: 规则原文，由具体引擎解释。
            answers: 任务级人工决策。
        Returns:
            更新成员、决策和时间的任务；已执行成员保持原样。
        Raises:
            OSError: 读取文件状态失败。
            ValueError: 规则解析或编译失败。
        """
        pending = tuple(change.source for change in batch.changes if not change.applied)
        fallback = {change.source: change for change in batch.changes}
        changes = self._changes(
            pending,
            rule_text,
            answers=answers,
            fallback=fallback,
        )
        by_source = {change.source: change for change in changes}
        merged = tuple(
            change if change.applied else by_source[change.source]
            for change in batch.changes
        )
        status = (
            derive_status(merged)
            if any(change.applied for change in merged)
            else "planned"
        )
        return replace(
            batch,
            changes=merged,
            answers=answers,
            status=status,
            updated=self._now(),
        )

    def _changes(
        self,
        paths: tuple[Path, ...],
        rule_text: str,
        *,
        answers: tuple[Answer, ...],
        fallback: Mapping[Path, Change],
    ) -> tuple[Change, ...]:
        """运行引擎并为每个路径构造成员。"""
        outcomes = self._engine.evaluate(
            rule_text,
            paths,
            facts=tuple(answer.to_fact() for answer in answers),
        )
        changes: list[Change] = []
        for path in paths:
            evaluation = outcomes.get(path)
            if evaluation is None:
                evaluation = Failed(f"引擎未返回文件结果：{path}")
            changes.append(
                to_change(
                    path,
                    evaluation,
                    fallback.get(path),
                    filesystem=self._filesystem,
                )
            )
        return tuple(changes)

    @staticmethod
    def _now() -> datetime:
        """返回当前 UTC 时间。"""
        return datetime.now(timezone.utc)
