"""应用错误的类型、消息和异常链。"""

import unittest
from datetime import datetime, timezone
from pathlib import Path

from sr.application.batch import Batch
from sr.application.errors import (
    ApplicationError,
    EngineError,
    RollbackError,
    StateWriteError,
    StoredError,
    UnfinishedBatchError,
)


class ErrorTest(unittest.TestCase):
    """验证可展示错误携带的信息。"""

    def test_unfinished_batch_carries_task(self) -> None:
        """未完成错误保存任务并给出恢复线索。"""
        batch = Batch(
            id="abcdef123456",
            dir=Path.cwd(),
            direction="forward",
            status="running",
            updated=datetime(2024, 1, 2, tzinfo=timezone.utc),
            changes=(),
        )
        error = UnfinishedBatchError(batch)
        self.assertIs(error.batch, batch)
        self.assertIn(batch.short_id, str(error))
        self.assertIsInstance(error, ApplicationError)

    def test_rollback_error_lists_failures(self) -> None:
        """回滚失败保存原因和具体失败位置。"""
        cause = ValueError("boom")
        error = RollbackError(cause, ("a.txt", "b.txt"))
        self.assertIs(error.cause, cause)
        self.assertEqual(error.failures, ("a.txt", "b.txt"))
        self.assertIn("操作失败：boom", str(error))
        self.assertIn("a.txt", str(error))
        self.assertIn("b.txt", str(error))

    def test_stored_error_from_plain_exception(self) -> None:
        """普通异常归一为类型和消息。"""
        stored = StoredError.from_error(ValueError("boom"))
        self.assertEqual(stored.type_name, "ValueError")
        self.assertEqual(str(stored), "boom")
        self.assertIsNone(stored.stage)

    def test_stored_error_from_engine_error(self) -> None:
        """引擎错误保留阶段和原因类型。"""
        cause = ValueError("inner")
        stored = StoredError.from_error(
            EngineError("matching: inner", stage="matching", cause=cause)
        )
        self.assertEqual(stored.type_name, "EngineError")
        self.assertEqual(stored.stage, "matching")
        self.assertEqual(stored.cause_type, "ValueError")

    def test_stored_error_passthrough(self) -> None:
        """已经是 StoredError 时原样返回。"""
        original = StoredError("Type", "message")
        self.assertIs(StoredError.from_error(original), original)

    def test_state_write_error_is_application_error(self) -> None:
        """状态写入错误属于应用错误层级。"""
        self.assertTrue(issubclass(StateWriteError, ApplicationError))


if __name__ == "__main__":
    unittest.main()
