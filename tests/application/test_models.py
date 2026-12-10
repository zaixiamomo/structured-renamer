"""应用模型的不变量：决策、改动、任务和账本。来源：docs/outer-architecture.md。"""

import unittest
from datetime import datetime, timezone
from pathlib import Path

from sr.application.answer import Answer
from sr.application.batch import Batch, derive_status
from sr.application.change import Change, FileStamp
from sr.application.errors import UnmatchedError
from sr.application.fact import Fact
from sr.application.gap import make_gap
from sr.application.ledger import Ledger
from sr.core.resolution.fact import Observation, Outcome


def _stamp() -> FileStamp:
    """构造一个测试文件快照。"""
    return FileStamp(parent=(1, 1), file=(2, 2), size=10, modified_ns=20)


def _batch(
    changes: tuple[Change, ...],
    *,
    batch_id: str = "abcdef123456",
    status: str = "planned",
) -> Batch:
    """构造以当前目录为根的任务。"""
    return Batch(
        id=batch_id,
        dir=Path.cwd(),
        direction="forward",
        status=status,
        updated=datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
        changes=changes,
    )


class AnswerTest(unittest.TestCase):
    """验证人工决策的字段和值约束。"""

    def test_valid_answer_becomes_human_fact(self) -> None:
        """合法决策转换为 human 来源的事实。"""
        answer = Answer(subject="/a.txt", field="title", value="A")
        fact = answer.to_fact()
        self.assertEqual(fact.source, "human")
        self.assertEqual(fact.value, "A")

    def test_empty_subject_rejected(self) -> None:
        """决策对象不能为空。"""
        with self.assertRaisesRegex(ValueError, "决策对象不能为空"):
            Answer(subject="", field="title", value="A")

    def test_invalid_field_rejected(self) -> None:
        """字段名必须是合法标识符。"""
        with self.assertRaisesRegex(ValueError, "合法标识符"):
            Answer(subject="/a.txt", field="a-b", value="A")

    def test_empty_value_rejected(self) -> None:
        """决策值不能为空。"""
        with self.assertRaisesRegex(ValueError, "决策值不能为空"):
            Answer(subject="/a.txt", field="title", value="")


class FactTest(unittest.TestCase):
    """验证事实和来源终态的非空与取值。"""

    def test_fact_requires_non_empty_fields(self) -> None:
        """事实的主体、字段和来源都不能为空。"""
        for kwargs in (
            {"subject": "", "field": "title", "value": "A", "source": "human"},
            {"subject": "/a", "field": "", "value": "A", "source": "human"},
            {"subject": "/a", "field": "title", "value": "A", "source": ""},
        ):
            with (
                self.subTest(kwargs=kwargs),
                self.assertRaisesRegex(ValueError, "不能为空"),
            ):
                Fact(**kwargs)

    def test_outcome_status_validated(self) -> None:
        """来源终态只能是四种状态。"""
        for status in ("produced", "missing", "failed", "ambiguous"):
            with self.subTest(status=status):
                Outcome(subject="/a", field="title", status=status, source="filename")
        with self.assertRaisesRegex(ValueError, "未知来源终态"):
            Outcome(subject="/a", field="title", status="other", source="filename")

    def test_observation_freezes_containers(self) -> None:
        """观察结果把容器规范为元组。"""
        observation = Observation(facts=[], outcomes=[])
        self.assertEqual(observation.facts, ())
        self.assertEqual(observation.outcomes, ())


class ChangeTest(unittest.TestCase):
    """验证逐文件改动的路径和状态约束。"""

    def test_cross_directory_target_rejected(self) -> None:
        """目标必须与源同目录。"""
        root = Path.cwd()
        with self.assertRaisesRegex(ValueError, "只允许同目录改名"):
            Change(
                source=root / "a.txt",
                target=root / "sub" / "b.txt",
                temporary=None,
                stamp=None,
            )

    def test_cross_directory_temporary_rejected(self) -> None:
        """临时路径必须与源同目录。"""
        root = Path.cwd()
        with self.assertRaisesRegex(ValueError, "临时路径必须在源文件所在目录"):
            Change(
                source=root / "a.txt",
                target=root / "b.txt",
                temporary=root / "sub" / ".tmp",
                stamp=None,
            )

    def test_applied_requires_target(self) -> None:
        """已执行成员必须有目标名。"""
        with self.assertRaisesRegex(ValueError, "必须有目标名"):
            Change(
                source=Path.cwd() / "a.txt",
                target=None,
                temporary=None,
                stamp=None,
                applied=True,
            )

    def test_can_move_requires_complete_state(self) -> None:
        """有快照、无错误、有缺口和名称变化时才可执行。"""
        root = Path.cwd()
        movable = Change(
            source=root / "a.txt",
            target=root / "b.txt",
            temporary=None,
            stamp=_stamp(),
        )
        self.assertTrue(movable.can_move)
        self.assertTrue(movable.ready is False)

    def test_unchanged_and_endpoints(self) -> None:
        """目标等于源时为未变化，端点方向明确。"""
        root = Path.cwd()
        source = root / "a.txt"
        change = Change(
            source=source,
            target=source,
            temporary=None,
            stamp=_stamp(),
        )
        self.assertTrue(change.unchanged)
        self.assertFalse(change.can_move)
        self.assertEqual(change.endpoints("forward"), (source, source))

    def test_unmatched_detection(self) -> None:
        """未匹配错误按跳过识别。"""
        change = Change(
            source=Path.cwd() / "a.txt",
            target=None,
            temporary=None,
            stamp=None,
            error=UnmatchedError("未匹配"),
        )
        self.assertTrue(change.unmatched)
        self.assertTrue(change.failed)

    def test_blocked_takes_precedence_over_failed(self) -> None:
        """有缺口时按阻断统计，不计入失败。"""
        root = Path.cwd()
        gap = make_gap(subject=str(root / "a.txt"), field="title", code="missing")
        change = Change(
            source=root / "a.txt",
            target=None,
            temporary=None,
            stamp=None,
            error=ValueError("x"),
            gaps=(gap,),
        )
        self.assertTrue(change.blocked)
        self.assertFalse(change.failed)


class BatchTest(unittest.TestCase):
    """验证任务统计、状态和决策约束。"""

    def test_counts_are_exclusive_and_sum_to_total(self) -> None:
        """五类统计互斥且总数等于成员数。"""
        root = Path.cwd()
        gap = make_gap(subject=str(root / "blocked.txt"), field="title", code="missing")
        changes = (
            Change(
                source=root / "applied.txt",
                target=root / "applied-new.txt",
                temporary=None,
                stamp=_stamp(),
                applied=True,
            ),
            Change(
                source=root / "blocked.txt",
                target=root / "blocked-new.txt",
                temporary=None,
                stamp=_stamp(),
                gaps=(gap,),
            ),
            Change(
                source=root / "failed.txt",
                target=root / "failed-new.txt",
                temporary=None,
                stamp=_stamp(),
                error=ValueError("x"),
            ),
            Change(
                source=root / "pending.txt",
                target=root / "pending-new.txt",
                temporary=None,
                stamp=_stamp(),
            ),
            Change(
                source=root / "skipped.txt",
                target=root / "skipped.txt",
                temporary=None,
                stamp=_stamp(),
            ),
        )
        counts = _batch(changes).counts()
        self.assertEqual(
            (
                counts.applied,
                counts.pending,
                counts.failed,
                counts.blocked,
                counts.skipped,
            ),
            (1, 1, 1, 1, 1),
        )
        self.assertEqual(sum(vars(counts).values()), len(changes))

    def test_invalid_task_fields_rejected(self) -> None:
        """标识、方向、状态和时间必须合法。"""
        root = Path.cwd()
        base = {
            "id": "x",
            "dir": root,
            "direction": "forward",
            "status": "planned",
            "updated": datetime(2024, 1, 2, tzinfo=timezone.utc),
            "changes": (),
        }
        for key, value, message in (
            ("id", "", "必须有标识"),
            ("direction", "sideways", "未知任务方向"),
            ("status", "done", "未知任务状态"),
            ("updated", datetime(2024, 1, 2), "必须包含时区"),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, message):
                Batch(**{**base, key: value})

    def test_duplicate_answers_rejected(self) -> None:
        """同一文件的同一字段只能有一条决策。"""
        answer = Answer(subject="/a.txt", field="title", value="A")
        with self.assertRaisesRegex(ValueError, "只能有一条人工决策"):
            Batch(
                id="x",
                dir=Path.cwd(),
                direction="forward",
                status="planned",
                updated=datetime(2024, 1, 2, tzinfo=timezone.utc),
                changes=(),
                answers=(answer, answer),
            )

    def test_relative_rule_path_rejected(self) -> None:
        """规则快照路径必须是绝对路径。"""
        with self.assertRaisesRegex(ValueError, "规则路径必须是绝对路径"):
            Batch(
                id="x",
                dir=Path.cwd(),
                direction="forward",
                status="planned",
                updated=datetime(2024, 1, 2, tzinfo=timezone.utc),
                changes=(),
                rule_path=Path("rule.yaml"),
            )

    def test_short_id_and_status_derivation(self) -> None:
        """短标识取前八位，状态按成员推导。"""
        batch = _batch((), batch_id="abcdef123456")
        self.assertEqual(batch.short_id, "abcdef12")
        self.assertEqual(derive_status(()), "applied")


class LedgerTest(unittest.TestCase):
    """验证账本查找、redo 栈和未完成任务约束。"""

    def _running(self, batch_id: str = "abcdef123456") -> Batch:
        """构造一个 running 任务。"""
        return _batch((), batch_id=batch_id, status="running")

    def test_find_by_full_id_and_prefix(self) -> None:
        """完整标识和唯一前缀都能定位任务。"""
        batch = _batch((), batch_id="abcdef123456")
        ledger = Ledger(batches=(batch,))
        self.assertIs(ledger.find("abcdef123456"), batch)
        self.assertIs(ledger.find("abcdef"), batch)

    def test_ambiguous_prefix_rejected(self) -> None:
        """前缀匹配多个任务时报候选。"""
        ledger = Ledger(
            batches=(
                _batch((), batch_id="abcdef123456"),
                _batch((), batch_id="abc999999999"),
            )
        )
        with self.assertRaisesRegex(ValueError, "前缀不唯一"):
            ledger.find("abc")

    def test_missing_task_rejected(self) -> None:
        """不存在的任务报错。"""
        with self.assertRaisesRegex(ValueError, "任务不存在"):
            Ledger().find("missing")

    def test_duplicate_ids_rejected(self) -> None:
        """任务标识不能重复。"""
        batch = _batch((), batch_id="same")
        with self.assertRaisesRegex(ValueError, "任务标识重复"):
            Ledger(batches=(batch, batch))

    def test_multiple_running_rejected(self) -> None:
        """同时只能有一个未完成任务。"""
        with self.assertRaisesRegex(ValueError, "同时只能有一个未完成任务"):
            Ledger(
                batches=(
                    _batch((), batch_id="one", status="running"),
                    _batch((), batch_id="two", status="running"),
                )
            )

    def test_redo_stack_requires_redoable_batch(self) -> None:
        """redo 栈只能引用已撤销任务。"""
        planned = _batch((), batch_id="planned", status="planned")
        with self.assertRaisesRegex(ValueError, "不可重做"):
            Ledger(batches=(planned,), redo_stack=("planned",))

    def test_redo_stack_cannot_reference_missing_batch(self) -> None:
        """redo 栈不能引用不存在的任务。"""
        with self.assertRaisesRegex(ValueError, "不存在的任务"):
            Ledger(redo_stack=("missing",))

    def test_push_redo_moves_to_top_without_duplicate(self) -> None:
        """压栈去重并放到栈顶。"""
        undone = _batch((), batch_id="undone", status="undone")
        ledger = Ledger(batches=(undone,), redo_stack=("undone",))
        pushed = ledger.push_redo("undone")
        self.assertEqual(pushed.redo_stack, ("undone",))

    def test_without_batch_removes_redo_reference(self) -> None:
        """删除任务时同时清理 redo 记录。"""
        undone = _batch((), batch_id="undone", status="undone")
        ledger = Ledger(batches=(undone,), redo_stack=("undone",))
        cleaned = ledger.without_batch("undone")
        self.assertEqual(cleaned.batches, ())
        self.assertEqual(cleaned.redo_stack, ())


if __name__ == "__main__":
    unittest.main()
