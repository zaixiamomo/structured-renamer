from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sr.application.answer import Answer
from sr.application.batch import Batch, TaskStatus, derive_status
from sr.application.errors import ApplicationError, UnfinishedBatchError
from sr.application.ledger import HistoryEntry, Ledger
from sr.application.planner import Planner
from sr.application.preflight import RenamePreflight
from sr.application.protocols import ExtenderProvider, FileSystem, RuleCodec, StateStore
from sr.application.transaction import Transaction
from sr.core.compilation.rule import Rule
from sr.core.compilation.template import Delimiters

_STATUS_LABELS = {
    "planned": "待执行",
    "partial": "部分完成",
    "applied": "已执行",
    "undone": "已撤销",
    "running": "未完成",
}


class RenameService:
    """plan、edit、apply、undo、redo 与历史查询的用例入口。"""

    def __init__(
        self,
        filesystem: FileSystem,
        codec: RuleCodec,
        store: StateStore,
        *,
        extenders: ExtenderProvider,
        delimiters: Delimiters,
        max_workers: int = 8,
    ) -> None:
        """保存用例依赖并校验线程数。

        Args:
            filesystem: 文件系统端口。
            codec: 规则编解码端口。
            store: 全局状态存储端口。
            extenders: 编译与任务运行所需的拓展能力端口。
            delimiters: 当前批次使用的全局模板定界符。
            max_workers: 分组求值线程数，必须是正整数。
        Raises:
            ValueError: max_workers 不是正整数。
        """
        self._filesystem = filesystem
        self._codec = codec
        self._store = store
        self._transaction = Transaction(filesystem, store)
        self._preflight = RenamePreflight(filesystem)
        self._planner = Planner(
            filesystem,
            extenders=extenders,
            max_workers=max_workers,
            delimiters=delimiters,
        )

    def plan(
        self,
        directory: Path | str,
        rule: Rule | Path | str,
    ) -> Batch:
        """扫描目录并保存一个待执行任务。

        Args:
            directory: 待处理目录。
            rule: Rule 对象或 YAML/JSON 规则文件路径。
        Returns:
            已检查的 planned 任务。
        Raises:
            ApplicationError: 存在未完成任务或状态不满足计划条件。
            OSError: 读取规则、扫描目录或写入账本失败。
            ValueError: 规则解析或编译失败。
            PipelineError: 核心管线前置条件不满足。
        """
        directory = self._filesystem.resolve(
            self._filesystem.normalize(Path(directory))
        )
        self._store.validate_target(directory)
        with self._locked_ledger() as ledger:
            self._ensure_no_running(ledger)
            excluded = self._excluded_temporaries(directory, ledger)
        if isinstance(rule, Rule):
            rule_path, rule_text, decoded = None, self._codec.encode(rule), rule
        else:
            rule_path = self._filesystem.normalize(Path(rule))
            rule_text = self._filesystem.read(rule_path)
            decoded = self._codec.decode(rule_text)
        if rule_path is not None:
            excluded.add(rule_path)

        batch = self._planner.plan(
            directory,
            decoded,
            rule_path=rule_path,
            rule_text=rule_text,
            excluded=tuple(excluded),
        )
        batch = self._preflight.check(batch, check_names=True)
        with self._locked_ledger() as ledger:
            self._ensure_no_running(ledger)
            self._store.save(ledger.with_batch(batch))
        return batch

    def edit(self, batch_id: str, answers: tuple[Answer, ...]) -> Batch:
        """用新的人工决策重算任务中尚未执行的成员。

        Args:
            batch_id: 任务完整标识或唯一前缀。
            answers: 该任务新的完整人工决策。
        Returns:
            更新决策和成员后的任务。
        Raises:
            ApplicationError: 任务状态不允许编辑或缺少规则快照。
            OSError: 读取文件状态或写入账本失败。
            ValueError: 规则解析或编译失败。
        """
        with self._locked_ledger() as ledger:
            batch = self._require_batch(ledger, batch_id)
            self._require_status(batch, ("planned", "partial"), "编辑")
            self._ensure_no_running(ledger)
            if not batch.rule_text:
                raise ApplicationError(
                    f"任务 {batch.short_id} 缺少规则快照，无法重新计划"
                )
            applied_subjects = {
                str(change.source) for change in batch.changes if change.applied
            }
            if any(answer.subject in applied_subjects for answer in answers):
                raise ApplicationError("已执行文件的决策不能再修改")
            kept = tuple(
                answer for answer in batch.answers if answer.subject in applied_subjects
            )
            decoded = self._codec.decode(batch.rule_text)
            replanned = self._planner.replan(
                batch,
                decoded,
                answers=(*kept, *answers),
            )
            replanned = self._preflight.check(replanned, check_names=True)
            self._store.save(ledger.with_batch(replanned))
            return replanned

    def apply(self, batch_id: str) -> Batch:
        """执行任务中所有当前可执行成员，保留失败和阻断成员。

        Args:
            batch_id: 任务完整标识或唯一前缀。
        Returns:
            更新执行状态后的任务。
        Raises:
            ApplicationError: 任务状态不允许执行。
            UnfinishedBatchError: 存在未完成任务。
            OSError: 访问文件系统或写入账本失败。
        """
        with self._locked_ledger() as ledger:
            running = ledger.running()
            if running is not None:
                raise UnfinishedBatchError(running)
            batch = self._require_batch(ledger, batch_id)
            self._require_status(batch, ("planned", "partial"), "执行")
            batch = self._preflight.check(batch, check_names=True)
            if not batch.movable:
                batch = replace(
                    batch,
                    status=derive_status(batch.changes),
                    updated=self._now(),
                )
                self._store.save(ledger.remove_redo(batch.id).with_batch(batch))
                return batch
            prepared = self._prepare(batch)
            prepared = replace(
                prepared,
                direction="forward",
                status="running",
                updated=self._now(),
            )
            result = self._transaction.execute(prepared, ledger)
            self._store.save(ledger.remove_redo(result.id).with_batch(result))
            return result

    def undo(self, batch_id: str) -> Batch:
        """撤销任务中已执行的文件，或把中断任务恢复为旧名。

        Args:
            batch_id: 任务完整标识或唯一前缀。
        Returns:
            更新方向与状态后的任务。
        Raises:
            ApplicationError: 任务没有可撤销成员或状态不允许撤销。
            OSError: 访问文件系统或写入账本失败。
        """
        with self._locked_ledger() as ledger:
            batch = self._require_batch(ledger, batch_id)
            self._require_status(batch, ("applied", "partial", "running"), "撤销")
            if batch.status == "running":
                result = self._transaction.recover(
                    batch,
                    ledger,
                    direction="backward",
                )
            else:
                self._ensure_no_running(ledger)
                if not any(change.applied for change in batch.changes):
                    raise ApplicationError(f"任务 {batch.short_id} 没有已执行项")
                prepared = replace(
                    batch,
                    direction="backward",
                    status="running",
                    updated=self._now(),
                )
                prepared = self._preflight.check(prepared, check_names=False)
                self._store.save(ledger.with_batch(prepared))
                result = self._transaction.recover(
                    prepared,
                    ledger,
                    direction="backward",
                )
            ledger = ledger.remove_redo(result.id).with_batch(result)
            if result.status == "undone":
                ledger = ledger.push_redo(result.id)
            self._store.save(ledger)
            return result

    def redo(self, batch_id: str) -> Batch:
        """重做已撤销任务，或把中断任务继续到新名。

        Args:
            batch_id: 任务完整标识或唯一前缀。
        Returns:
            更新方向与状态后的任务。
        Raises:
            ApplicationError: 任务尚未撤销或状态不允许重做。
            UnfinishedBatchError: 存在其他未完成任务。
            OSError: 访问文件系统或写入账本失败。
        """
        with self._locked_ledger() as ledger:
            batch = self._require_batch(ledger, batch_id)
            self._require_status(batch, ("undone", "running"), "重做")
            if batch.status == "running":
                result = self._transaction.recover(
                    batch,
                    ledger,
                    direction="forward",
                )
                ledger = ledger.remove_redo(result.id).with_batch(result)
                self._store.save(ledger)
                return result
            self._ensure_no_running(ledger)
            prepared = replace(
                batch,
                direction="forward",
                status="running",
                updated=self._now(),
            )
            prepared = self._preflight.check(prepared, check_names=True)
            if not prepared.movable:
                result = replace(
                    prepared,
                    status=derive_status(prepared.changes),
                    updated=self._now(),
                )
                self._store.save(ledger.remove_redo(result.id).with_batch(result))
                return result
            prepared = self._prepare(prepared)
            result = self._transaction.execute(prepared, ledger)
            self._store.save(ledger.remove_redo(result.id).with_batch(result))
            return result

    def discard(self, batch_id: str) -> Batch:
        """删除尚未执行且没有已执行成员的任务。

        Args:
            batch_id: 任务完整标识或唯一前缀。
        Returns:
            被删除的任务快照。
        Raises:
            ApplicationError: 任务已执行或状态不允许丢弃。
            OSError: 写入账本失败。
        """
        with self._locked_ledger() as ledger:
            batch = self._require_batch(ledger, batch_id)
            self._require_status(batch, ("planned", "undone"), "丢弃")
            if any(change.applied for change in batch.changes):
                raise ApplicationError(
                    f"任务 {batch.short_id} 已执行，请先运行 sr undo"
                )
            self._store.save(ledger.without_batch(batch.id))
            return batch

    def find_batch(self, batch_id: str) -> Batch:
        """按标识返回任务快照。

        Args:
            batch_id: 完整标识或不产生歧义的前缀。
        Returns:
            账本中标识匹配的任务。
        Raises:
            ApplicationError: 任务不存在、账本损坏或状态文件无法读取。
        """
        with self._locked_ledger() as ledger:
            return self._require_batch(ledger, batch_id)

    def history(self, directory: Path | str | None = None) -> tuple[HistoryEntry, ...]:
        """从新到旧返回全部任务及其可重做状态。

        Args:
            directory: 只返回该目录的任务；省略时返回全部。
        Returns:
            按更新时间倒序排列的历史快照。
        Raises:
            ApplicationError: 账本损坏。
            OSError: 状态文件无法读取。
        """
        directory_path = self._filter_directory(directory)
        with self._locked_ledger() as ledger:
            redoable = set(ledger.redo_stack)
            entries = (
                HistoryEntry(batch, batch.id in redoable)
                for batch in ledger.batches
                if directory_path is None or batch.dir == directory_path
            )
            return tuple(
                sorted(entries, key=lambda entry: entry.batch.updated, reverse=True)
            )

    @contextmanager
    def _locked_ledger(self) -> Iterator[Ledger]:
        """持有全局锁并读取当前账本。"""
        with self._store.lock():
            yield self._store.load()

    def _ensure_no_running(self, ledger: Ledger) -> None:
        """拒绝在存在未完成任务时开始新操作。"""
        running = ledger.running()
        if running is not None:
            raise UnfinishedBatchError(running)

    def _require_status(
        self,
        batch: Batch,
        statuses: tuple[TaskStatus, ...],
        action: str,
    ) -> None:
        """校验任务状态并给出可行动的错误。"""
        if batch.status in statuses:
            return
        current = _STATUS_LABELS.get(batch.status, batch.status)
        expected = "、".join(_STATUS_LABELS.get(status, status) for status in statuses)
        raise ApplicationError(
            f"任务 {batch.short_id} 当前为{current}，不能{action}；需要{expected}状态"
        )

    def _require_batch(self, ledger: Ledger, batch_id: str) -> Batch:
        """按标识查找任务，不存在时转换为应用错误。"""
        try:
            return ledger.find(batch_id)
        except ValueError as exc:
            raise ApplicationError(str(exc)) from exc

    def _prepare(self, batch: Batch) -> Batch:
        """为可执行成员生成并登记同目录临时路径。"""
        reserved = {
            self._filesystem.key(path)
            for change in batch.changes
            if change.can_move
            for path in (change.source, change.target)
            if path is not None
        }
        changes = []
        for change in batch.changes:
            if not change.can_move:
                changes.append(change)
                continue
            while True:
                candidate = change.source.with_name(f".sr-{uuid4().hex}.tmp")
                key = self._filesystem.key(candidate)
                if key not in reserved and not self._filesystem.exists(candidate):
                    reserved.add(key)
                    break
            changes.append(replace(change, temporary=candidate, error=None))
        return replace(batch, changes=tuple(changes))

    def _excluded_temporaries(self, directory: Path, ledger: Ledger) -> set[Path]:
        """只排除当前目录内仍然存在的临时文件。"""
        return {
            path
            for path in ledger.temporary_paths()
            if path.is_relative_to(directory) and self._filesystem.exists(path)
        }

    def _filter_directory(self, directory: Path | str | None) -> Path | None:
        """解析可选目录；查询历史不要求目录仍存在。"""
        return (
            None
            if directory is None
            else self._filesystem.normalize(Path(directory), resolve=True)
        )

    @staticmethod
    def _now() -> datetime:
        """返回当前 UTC 时间。"""
        return datetime.now(timezone.utc)
