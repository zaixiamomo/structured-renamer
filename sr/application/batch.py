"""改名任务及其成员统计。"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from sr.application.answer import Answer
from sr.application.change import Change, validate_paths
from sr.application.gap import Gap, aggregate_gaps

Direction = Literal["forward", "backward"]
TaskStatus = Literal["planned", "partial", "applied", "undone", "running"]

SHORT_ID_LENGTH = 8


@dataclass(frozen=True)
class BatchCounts:
    """任务中已执行、待执行、失败、阻断和跳过的文件数量。"""

    applied: int
    pending: int
    failed: int
    blocked: int
    skipped: int


@dataclass(frozen=True)
class Batch:
    """一次 plan、apply、undo 或 redo 的完整任务状态。"""

    id: str
    dir: Path
    direction: Direction
    status: TaskStatus
    updated: datetime
    changes: tuple[Change, ...]
    answers: tuple[Answer, ...] = ()
    rule_path: Path | None = None
    rule_text: str = ""
    rule_engine: str = "legacy"

    def __post_init__(self) -> None:
        """校验标识、方向、状态、时间、路径和人工决策。"""
        object.__setattr__(self, "changes", tuple(self.changes))
        object.__setattr__(
            self,
            "answers",
            tuple(
                sorted(self.answers, key=lambda answer: (answer.subject, answer.field))
            ),
        )
        if not self.id:
            raise ValueError("任务必须有标识")
        if self.direction not in ("forward", "backward"):
            raise ValueError("未知任务方向")
        if self.status not in ("planned", "partial", "applied", "undone", "running"):
            raise ValueError("未知任务状态")
        if self.updated.tzinfo is None or self.updated.utcoffset() is None:
            raise ValueError("任务时间必须包含时区")
        if self.rule_path is not None and not self.rule_path.is_absolute():
            raise ValueError("规则路径必须是绝对路径")
        if not isinstance(self.rule_text, str):
            raise TypeError("规则文本必须是字符串")
        if self.rule_engine not in ("legacy", "kernel"):
            raise ValueError(f"未知规则内核：{self.rule_engine}")
        keys = [(answer.subject, answer.field) for answer in self.answers]
        if len(keys) != len(set(keys)):
            raise ValueError("同一文件的同一字段只能有一条人工决策")
        validate_paths(
            self.dir,
            (
                path
                for change in self.changes
                for path in (change.source, change.target)
                if path is not None
            ),
        )

    @property
    def short_id(self) -> str:
        """返回用于展示和输入的短标识。"""
        return self.id[:SHORT_ID_LENGTH]

    @property
    def has_errors(self) -> bool:
        """判断任务是否包含失败或阻断成员。"""
        return any(change.failed or change.blocked for change in self.changes)

    def counts(self) -> BatchCounts:
        """按已执行、待执行、失败、阻断和跳过统计成员。

        Returns:
            五类数量之和等于任务成员总数。
        """
        applied = pending = failed = blocked = skipped = 0
        for change in self.changes:
            if change.blocked:
                blocked += 1
            elif change.failed:
                failed += 1
            elif change.applied:
                applied += 1
            elif change.can_move:
                pending += 1
            else:
                skipped += 1
        return BatchCounts(
            applied=applied,
            pending=pending,
            failed=failed,
            blocked=blocked,
            skipped=skipped,
        )

    @property
    def movable(self) -> tuple[Change, ...]:
        """按原顺序返回尚未执行且需要改名的成员。"""
        return tuple(change for change in self.changes if change.can_move)

    @property
    def ready(self) -> tuple[Change, ...]:
        """按原顺序返回已分配临时路径的待执行成员。"""
        return tuple(change for change in self.changes if change.ready)

    @property
    def gaps(self) -> tuple[Gap, ...]:
        """按稳定 key 聚合并返回任务中的未解决问题。"""
        return aggregate_gaps(
            tuple(gap for change in self.changes for gap in change.gaps)
        )

    def answers_for(self, subject: Path | str) -> tuple[Answer, ...]:
        """返回指定文件的人工决策。"""
        key = str(subject)
        return tuple(answer for answer in self.answers if answer.subject == key)


def derive_status(
    changes: tuple[Change, ...],
    *,
    interrupted: bool = False,
) -> TaskStatus:
    """根据成员状态推导任务状态。

    Args:
        changes: 任务的全部成员。
        interrupted: 是否有成员停在临时路径、需要恢复。
    Returns:
        running、applied、partial 或 planned。
    """
    if interrupted:
        return "running"
    applied = any(change.applied for change in changes)
    remaining = any(
        change.blocked or change.failed or change.can_move for change in changes
    )
    if applied:
        return "partial" if remaining else "applied"
    if remaining:
        return "planned"
    return "applied"
