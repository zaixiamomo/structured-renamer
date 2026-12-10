"""持锁账本的一次用例事务。"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from sr.application.batch import Batch, TaskStatus
from sr.application.errors import ApplicationError, UnfinishedBatchError
from sr.application.ledger import Ledger
from sr.application.protocols import StateStore

_STATUS_LABELS = {
    "planned": "待执行",
    "partial": "部分完成",
    "applied": "已执行",
    "undone": "已撤销",
    "running": "未完成",
}


@dataclass(frozen=True, slots=True)
class Session:
    """一次用例期间持有的账本快照与保存入口。"""

    ledger: Ledger
    store: StateStore

    def batch(self, batch_id: str) -> Batch:
        """按标识查找任务，不存在时转换为应用错误。"""
        try:
            return self.ledger.find(batch_id)
        except ValueError as exc:
            raise ApplicationError(str(exc)) from exc

    def require_status(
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

    def ensure_idle(self) -> None:
        """拒绝在存在未完成任务时开始新操作。"""
        running = self.ledger.running()
        if running is not None:
            raise UnfinishedBatchError(running)

    def save(self, ledger: Ledger) -> None:
        """保存账本快照。"""
        self.store.save(ledger)


@contextmanager
def open_session(store: StateStore) -> Iterator[Session]:
    """持锁读取账本，退出时释放锁。"""
    with store.lock():
        yield Session(store.load(), store)
