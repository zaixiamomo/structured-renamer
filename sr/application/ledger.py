"""全局账本与历史条目。"""

from dataclasses import dataclass, replace
from pathlib import Path

from sr.application.batch import Batch


@dataclass(frozen=True)
class HistoryEntry:
    """历史中的任务及其当前是否可重做。"""

    batch: Batch
    redoable: bool


@dataclass(frozen=True)
class Ledger:
    """全局账本中的全部任务与 redo 栈。"""

    batches: tuple[Batch, ...] = ()
    redo_stack: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """校验任务标识、redo 栈和未完成任务约束。"""
        object.__setattr__(self, "batches", tuple(self.batches))
        object.__setattr__(self, "redo_stack", tuple(self.redo_stack))
        ids = [batch.id for batch in self.batches]
        if len(ids) != len(set(ids)):
            raise ValueError("任务标识重复")
        if len(self.redo_stack) != len(set(self.redo_stack)):
            raise ValueError("redo 栈重复")
        running = [batch for batch in self.batches if batch.status == "running"]
        if len(running) > 1:
            raise ValueError("同时只能有一个未完成任务")
        by_id = {batch.id: batch for batch in self.batches}
        for batch_id in self.redo_stack:
            batch = by_id.get(batch_id)
            if batch is None:
                raise ValueError("redo 栈引用了不存在的任务")
            # redo 开始后任务会成为 forward running，成功后从栈中移除。
            if not (
                batch.status == "undone"
                or (batch.status == "running" and batch.direction == "forward")
            ):
                raise ValueError("redo 栈引用了不可重做的任务")

    def find(self, batch_id: str) -> Batch:
        """按完整标识或唯一前缀查找任务。

        Args:
            batch_id: 完整标识或不产生歧义的前缀。
        Returns:
            唯一匹配的任务；完整标识优先。
        Raises:
            ValueError: 标识为空、不存在或前缀匹配多个任务。
        """
        if not batch_id:
            raise ValueError("任务标识不能为空")
        prefix = batch_id.lower()
        for batch in self.batches:
            if batch.id.lower() == prefix:
                return batch
        matches = [
            batch for batch in self.batches if batch.id.lower().startswith(prefix)
        ]
        if not matches:
            raise ValueError(f"任务不存在：{batch_id}")
        if len(matches) > 1:
            candidates = "、".join(
                f"{batch.short_id}（{batch.dir}）" for batch in matches
            )
            raise ValueError(f"任务前缀不唯一：{batch_id}；候选：{candidates}")
        return matches[0]

    def with_batch(self, batch: Batch) -> "Ledger":
        """替换同标识任务；不存在时追加。

        Args:
            batch: 待写入的任务快照。
        Returns:
            保留其他任务顺序的新账本。
        Raises:
            ValueError: 更新后违反账本或 redo 栈约束。
        """
        found = False
        batches: list[Batch] = []
        for current in self.batches:
            if current.id == batch.id:
                batches.append(batch)
                found = True
            else:
                batches.append(current)
        if not found:
            batches.append(batch)
        return replace(self, batches=tuple(batches))

    def without_batch(self, batch_id: str) -> "Ledger":
        """移除指定任务及其 redo 记录。"""
        return replace(
            self,
            batches=tuple(batch for batch in self.batches if batch.id != batch_id),
            redo_stack=tuple(item for item in self.redo_stack if item != batch_id),
        )

    def running(self) -> Batch | None:
        """返回唯一的未完成任务；不存在时返回 None。"""
        return next(
            (batch for batch in self.batches if batch.status == "running"),
            None,
        )

    def redo_target(self) -> Batch | None:
        """返回 redo 栈顶任务；栈为空时为 None。"""
        return self.find(self.redo_stack[-1]) if self.redo_stack else None

    def push_redo(self, batch_id: str) -> "Ledger":
        """把任务压入 redo 栈，去重后放到栈顶。"""
        stack = tuple(item for item in self.redo_stack if item != batch_id)
        return replace(self, redo_stack=(*stack, batch_id))

    def remove_redo(self, batch_id: str) -> "Ledger":
        """返回从 redo 栈移除指定标识后的账本。"""
        return replace(
            self,
            redo_stack=tuple(item for item in self.redo_stack if item != batch_id),
        )

    def temporary_paths(self) -> tuple[Path, ...]:
        """按任务和成员顺序返回账本记录的全部临时路径。"""
        return tuple(
            change.temporary
            for batch in self.batches
            for change in batch.changes
            if change.temporary is not None
        )
