from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sr.application.answer import Answer
from sr.application.batch import Batch, derive_status
from sr.application.errors import ApplicationError
from sr.application.ledger import HistoryEntry, Ledger
from sr.application.preflight import RenamePreflight
from sr.application.protocols import FileSystem, PlannerPort, RuleCodec, StateStore
from sr.application.session import open_session
from sr.application.transaction import Transaction


class RenameService:
    """plan、edit、apply、undo、redo 与历史查询的用例入口。"""

    def __init__(
        self,
        filesystem: FileSystem,
        codec: RuleCodec,
        store: StateStore,
        *,
        planner: PlannerPort,
    ) -> None:
        """保存用例依赖。

        Args:
            filesystem: 文件系统端口。
            codec: 规则编解码端口，仅用于序列化规则对象。
            store: 全局状态存储端口。
            planner: 扫描目录并生成任务的规划端口。
        """
        self._filesystem = filesystem
        self._codec = codec
        self._store = store
        self._transaction = Transaction(filesystem, store)
        self._preflight = RenamePreflight(filesystem)
        self._planner = planner

    @property
    def engine_name(self) -> str:
        """返回当前服务使用的规则内核标记。"""
        return self._planner.engine_name

    def plan(
        self,
        directory: Path | str,
        rule: object,
    ) -> Batch:
        """扫描目录并保存一个待执行任务。

        Args:
            directory: 待处理目录。
            rule: 规则声明对象或 YAML/JSON 规则文件路径。
        Returns:
            已检查的 planned 任务。
        Raises:
            ApplicationError: 存在未完成任务或状态不满足计划条件。
            OSError: 读取规则、扫描目录或写入账本失败。
            ValueError: 规则解析或编译失败。
        """
        directory = self._filesystem.resolve(
            self._filesystem.normalize(Path(directory))
        )
        self._store.validate_target(directory)
        with open_session(self._store) as session:
            session.ensure_idle()
            excluded = self._excluded_temporaries(directory, session.ledger)
        if isinstance(rule, (str, Path)):
            rule_path = self._filesystem.normalize(Path(rule))
            rule_text = self._filesystem.read(rule_path)
        else:
            rule_path, rule_text = None, self._codec.encode(rule)
        if rule_path is not None:
            excluded.add(rule_path)

        batch = self._planner.plan(
            directory,
            rule_text,
            rule_path=rule_path,
            excluded=tuple(excluded),
        )
        batch = self._preflight.check(batch, check_names=True)
        with open_session(self._store) as session:
            session.ensure_idle()
            session.save(session.ledger.with_batch(batch))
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
        with open_session(self._store) as session:
            batch = session.batch(batch_id)
            session.require_status(batch, ("planned", "partial"), "编辑")
            if batch.rule_engine != self._planner.engine_name:
                raise ApplicationError(
                    f"任务 {batch.short_id} 由{batch.rule_engine}内核创建，"
                    "当前服务暂不支持 edit"
                )
            session.ensure_idle()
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
            replanned = self._planner.replan(
                batch,
                batch.rule_text,
                answers=(*kept, *answers),
            )
            replanned = self._preflight.check(replanned, check_names=True)
            session.save(session.ledger.with_batch(replanned))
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
        with open_session(self._store) as session:
            session.ensure_idle()
            batch = session.batch(batch_id)
            session.require_status(batch, ("planned", "partial"), "执行")
            batch = self._preflight.check(batch, check_names=True)
            if not batch.movable:
                batch = replace(
                    batch,
                    status=derive_status(batch.changes),
                    updated=self._now(),
                )
                session.save(session.ledger.remove_redo(batch.id).with_batch(batch))
                return batch
            prepared = self._prepare(batch)
            prepared = replace(
                prepared,
                direction="forward",
                status="running",
                updated=self._now(),
            )
            result = self._transaction.execute(prepared, session.ledger)
            session.save(session.ledger.remove_redo(result.id).with_batch(result))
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
        with open_session(self._store) as session:
            batch = session.batch(batch_id)
            session.require_status(batch, ("applied", "partial", "running"), "撤销")
            if batch.status == "running":
                result = self._transaction.recover(
                    batch,
                    session.ledger,
                    direction="backward",
                )
            else:
                session.ensure_idle()
                if not any(change.applied for change in batch.changes):
                    raise ApplicationError(f"任务 {batch.short_id} 没有已执行项")
                prepared = replace(
                    batch,
                    direction="backward",
                    status="running",
                    updated=self._now(),
                )
                prepared = self._preflight.check(prepared, check_names=False)
                session.save(session.ledger.with_batch(prepared))
                result = self._transaction.recover(
                    prepared,
                    session.ledger,
                    direction="backward",
                )
            ledger = session.ledger.remove_redo(result.id).with_batch(result)
            if result.status == "undone":
                ledger = ledger.push_redo(result.id)
            session.save(ledger)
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
        with open_session(self._store) as session:
            batch = session.batch(batch_id)
            session.require_status(batch, ("undone", "running"), "重做")
            if batch.status == "running":
                result = self._transaction.recover(
                    batch,
                    session.ledger,
                    direction="forward",
                )
                session.save(session.ledger.remove_redo(result.id).with_batch(result))
                return result
            session.ensure_idle()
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
                session.save(session.ledger.remove_redo(result.id).with_batch(result))
                return result
            prepared = self._prepare(prepared)
            result = self._transaction.execute(prepared, session.ledger)
            session.save(session.ledger.remove_redo(result.id).with_batch(result))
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
        with open_session(self._store) as session:
            batch = session.batch(batch_id)
            session.require_status(batch, ("planned", "undone"), "丢弃")
            if any(change.applied for change in batch.changes):
                raise ApplicationError(
                    f"任务 {batch.short_id} 已执行，请先运行 sr undo"
                )
            session.save(session.ledger.without_batch(batch.id))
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
        with open_session(self._store) as session:
            return session.batch(batch_id)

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
        with open_session(self._store) as session:
            redoable = set(session.ledger.redo_stack)
            entries = (
                HistoryEntry(batch, batch.id in redoable)
                for batch in session.ledger.batches
                if directory_path is None or batch.dir == directory_path
            )
            return tuple(
                sorted(entries, key=lambda entry: entry.batch.updated, reverse=True)
            )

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
