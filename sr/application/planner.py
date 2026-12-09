"""扫描目录并按规则生成或重算改名任务。"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sr.application.answer import Answer
from sr.application.batch import Batch, derive_status
from sr.application.change import Change
from sr.application.protocols import ExtenderProvider, FileSystem
from sr.core.compilation.rule import Rule, RuleCompiler
from sr.core.compilation.template import Delimiters
from sr.core.runtime.errors import BlockedError
from sr.core.runtime.run import run_compiled
from sr.core.runtime.state import FileState


class Planner:
    """扫描目录、运行规则并生成任务成员。"""

    def __init__(
        self,
        filesystem: FileSystem,
        *,
        extenders: ExtenderProvider,
        delimiters: Delimiters,
        max_workers: int = 8,
    ) -> None:
        """保存计划所需的端口与拓展资源。

        Args:
            filesystem: 文件系统端口。
            extenders: 编译与任务运行所需的拓展能力端口。
            delimiters: 当前批次使用的全局模板定界符。
            max_workers: 分组求值线程数，必须是正整数。
        Raises:
            ValueError: max_workers 不是正整数。
        """
        if type(max_workers) is not int or max_workers < 1:
            raise ValueError("max_workers 必须是正整数")
        self._filesystem = filesystem
        self._extenders = extenders
        self._max_workers = max_workers
        self._delimiters = delimiters

    def plan(
        self,
        directory: Path,
        rule: Rule,
        *,
        rule_path: Path | None,
        rule_text: str,
        excluded: tuple[Path, ...] = (),
    ) -> Batch:
        """扫描目录并生成 planned 任务。

        Args:
            directory: 待处理目录。
            rule: 已解码的规则。
            rule_path: 规则文件路径；通过 API 传入规则对象时可为 None。
            rule_text: 规则原文，用于后续重新计划。
            excluded: 需要从扫描结果排除的文件。
        Returns:
            包含全部扫描文件与逐项错误的 planned 任务。
        Raises:
            OSError: 扫描目录失败。
            ValueError: 规则编译失败。
            PipelineError: 核心管线前置条件不满足。
        """
        paths = self._filesystem.scan(directory, excluded)
        changes = self._evaluate_changes(paths, rule, answers=(), fallback={})
        return Batch(
            id=uuid4().hex,
            dir=directory,
            direction="forward",
            status="planned",
            updated=self._now(),
            changes=changes,
            rule_path=rule_path,
            rule_text=rule_text,
        )

    def replan(
        self,
        batch: Batch,
        rule: Rule,
        *,
        answers: tuple[Answer, ...],
    ) -> Batch:
        """用新的人工决策重算尚未执行的成员。

        Args:
            batch: 当前任务；已执行成员保持不变。
            rule: 已解码的规则。
            answers: 任务级人工决策。
        Returns:
            更新成员、决策和时间的任务；已执行成员保持原样。
        Raises:
            OSError: 读取文件状态失败。
            ValueError: 规则编译失败。
            PipelineError: 核心管线前置条件不满足。
        """
        pending = tuple(change.source for change in batch.changes if not change.applied)
        fallback = {change.source: change for change in batch.changes}
        changes = self._evaluate_changes(
            pending,
            rule,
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

    def _evaluate_changes(
        self,
        paths: tuple[Path, ...],
        rule: Rule,
        *,
        answers: tuple[Answer, ...],
        fallback: Mapping[Path, Change],
    ) -> tuple[Change, ...]:
        """运行规则并为每个路径构造成员。"""
        results = self._evaluate(paths, rule, answers=answers)
        changes: list[Change] = []
        for path in paths:
            result = results[path]
            target, error = None, result.error
            if error is None:
                try:
                    if result.result is None:
                        raise ValueError("核心未返回名称主体")
                    # 核心只生成名称主体，原后缀统一保留。
                    target = path.with_name(result.result + path.suffix)
                except ValueError as exc:
                    error = exc
            gaps = error.gaps if isinstance(error, BlockedError) else ()
            stamp = None
            try:
                stamp = self._filesystem.stat(path)
            except (OSError, ValueError) as exc:
                previous = fallback.get(path)
                stamp = previous.stamp if previous is not None else None
                if error is None:
                    error, gaps = exc, ()
            changes.append(
                Change(
                    source=path,
                    target=target,
                    temporary=None,
                    stamp=stamp,
                    error=error,
                    gaps=gaps,
                )
            )
        return tuple(changes)

    def _evaluate(
        self,
        paths: tuple[Path, ...],
        rule: Rule,
        *,
        answers: tuple[Answer, ...],
    ) -> Mapping[Path, FileState]:
        """编译规则、创建所需拓展并运行核心管线。"""
        compiled = RuleCompiler(
            delimiters=self._delimiters,
            extenders=self._extenders.extenders,
        ).compile(rule)
        required = (
            node.name for producers in compiled.producers.values() for node in producers
        )
        extenders = self._extenders.create_batch(required)
        return run_compiled(
            paths,
            (compiled,),
            extenders=extenders,
            facts=tuple(answer.to_fact() for answer in answers),
            max_workers=self._max_workers,
        )

    @staticmethod
    def _now() -> datetime:
        """返回当前 UTC 时间。"""
        return datetime.now(timezone.utc)
