"""执行、失败恢复和状态收敛。来源：docs/core-architecture.md#错误边界。"""

import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.adapters.filesystem import LocalFileSystem
from sr.adapters.state_codec import StateCodec
from sr.adapters.state_store import LocalStateStore
from sr.application.batch import Batch
from sr.application.change import Change
from sr.application.errors import ApplicationError
from sr.application.ledger import Ledger
from sr.application.transaction import Transaction


class TransactionTest(unittest.TestCase):
    """验证事务执行和中断恢复。"""

    def _setup(self, root: str) -> tuple[Path, Path, LocalFileSystem, Transaction]:
        """创建文件目录、状态目录和事务。"""
        base = Path(root)
        files = base / "files"
        state = base / "state"
        files.mkdir()
        state.mkdir()
        filesystem = LocalFileSystem()
        store = LocalStateStore(state, StateCodec())
        return files, state, filesystem, Transaction(filesystem, store)

    def _batch(
        self,
        directory: Path,
        source: Path,
        target: Path,
        temporary: Path,
        stamp,
        *,
        batch_id: str = "batch",
    ) -> Batch:
        """构造准备执行的 running 任务。"""
        return Batch(
            id=batch_id,
            dir=directory,
            direction="forward",
            status="running",
            updated=datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
            changes=(
                Change(
                    source=source,
                    target=target,
                    temporary=temporary,
                    stamp=stamp,
                ),
            ),
        )

    def test_execute_moves_source_to_target(self) -> None:
        """执行通过临时路径把源改到目标。"""
        with TemporaryDirectory() as root:
            files, _, filesystem, transaction = self._setup(root)
            source = files / "a.txt"
            target = files / "b.txt"
            temporary = files / ".tmp"
            source.write_text("x", encoding="utf-8")
            batch = self._batch(
                files,
                source,
                target,
                temporary,
                filesystem.stat(source),
            )
            result = transaction.execute(batch, Ledger(batches=(batch,)))
            self.assertEqual(result.status, "applied")
            self.assertTrue(result.changes[0].applied)
            self.assertFalse(source.exists())
            self.assertEqual(target.read_text(encoding="utf-8"), "x")
            self.assertFalse(temporary.exists())

    def test_execute_rejects_non_running_batch(self) -> None:
        """只能执行 running 任务。"""
        with TemporaryDirectory() as root:
            files, _, filesystem, transaction = self._setup(root)
            source = files / "a.txt"
            source.write_text("x", encoding="utf-8")
            batch = self._batch(
                files,
                source,
                files / "b.txt",
                files / ".tmp",
                filesystem.stat(source),
            )
            planned = Batch(
                id=batch.id,
                dir=batch.dir,
                direction="forward",
                status="planned",
                updated=batch.updated,
                changes=batch.changes,
            )
            with self.assertRaisesRegex(ApplicationError, "只能执行 running"):
                transaction.execute(planned, Ledger(batches=(planned,)))

    def test_target_occupied_leaves_running_and_recovers_backward(self) -> None:
        """目标被占用时停在临时路径，撤销可恢复原名。"""
        with TemporaryDirectory() as root:
            files, _, filesystem, transaction = self._setup(root)
            source = files / "a.txt"
            target = files / "b.txt"
            temporary = files / ".tmp"
            source.write_text("source", encoding="utf-8")
            target.write_text("occupied", encoding="utf-8")
            batch = self._batch(
                files,
                source,
                target,
                temporary,
                filesystem.stat(source),
            )
            result = transaction.execute(batch, Ledger(batches=(batch,)))
            self.assertEqual(result.status, "running")
            self.assertIsNotNone(result.changes[0].error)
            self.assertFalse(source.exists())
            self.assertTrue(temporary.exists())
            self.assertEqual(target.read_text(encoding="utf-8"), "occupied")

            recovered = transaction.recover(
                result,
                Ledger(batches=(result,)),
                direction="backward",
            )
            self.assertEqual(recovered.status, "undone")
            self.assertEqual(source.read_text(encoding="utf-8"), "source")
            self.assertFalse(temporary.exists())
            self.assertEqual(target.read_text(encoding="utf-8"), "occupied")

    def test_recover_dry_run_does_not_move(self) -> None:
        """dry_run 只定位并标记，不移动文件。"""
        with TemporaryDirectory() as root:
            files, _, filesystem, transaction = self._setup(root)
            source = files / "a.txt"
            target = files / "b.txt"
            temporary = files / ".tmp"
            source.write_text("source", encoding="utf-8")
            target.write_text("occupied", encoding="utf-8")
            batch = self._batch(
                files,
                source,
                target,
                temporary,
                filesystem.stat(source),
            )
            result = transaction.execute(batch, Ledger(batches=(batch,)))
            preview = transaction.recover(
                result,
                Ledger(batches=(result,)),
                direction="backward",
                dry_run=True,
            )
            self.assertEqual(preview.status, "running")
            self.assertTrue(temporary.exists())
            self.assertFalse(source.exists())

    def test_missing_file_is_reported(self) -> None:
        """文件位置无法确认时产生错误，不猜测。"""
        with TemporaryDirectory() as root:
            files, _, filesystem, transaction = self._setup(root)
            source = files / "a.txt"
            source.write_text("x", encoding="utf-8")
            stamp = filesystem.stat(source)
            source.unlink()
            batch = self._batch(
                files,
                source,
                files / "b.txt",
                files / ".tmp",
                stamp,
            )
            result = transaction.recover(
                batch,
                Ledger(batches=(batch,)),
                direction="backward",
                dry_run=True,
            )
            self.assertIn("无法确认文件位置", str(result.changes[0].error))
            self.assertEqual(result.status, "running")

    def test_execute_rejects_other_running_batch(self) -> None:
        """存在其他未完成任务时拒绝执行。"""
        with TemporaryDirectory() as root:
            files, _, filesystem, transaction = self._setup(root)
            source = files / "a.txt"
            source.write_text("x", encoding="utf-8")
            batch = self._batch(
                files,
                source,
                files / "b.txt",
                files / ".tmp",
                filesystem.stat(source),
                batch_id="batch",
            )
            other = self._batch(
                files,
                source,
                files / "b.txt",
                files / ".tmp",
                filesystem.stat(source),
                batch_id="other",
            )
            with self.assertRaisesRegex(ApplicationError, "存在其他未完成任务"):
                transaction.execute(batch, Ledger(batches=(other,)))

    def test_execute_missing_source_reports_error(self) -> None:
        """源文件在快照后消失时记录错误并保持中断。"""
        with TemporaryDirectory() as root:
            files, _, filesystem, transaction = self._setup(root)
            source = files / "a.txt"
            source.write_text("x", encoding="utf-8")
            stamp = filesystem.stat(source)
            source.unlink()
            batch = self._batch(
                files,
                source,
                files / "b.txt",
                files / ".tmp",
                stamp,
            )
            result = transaction.execute(batch, Ledger(batches=(batch,)))
            self.assertEqual(result.status, "running")
            self.assertIsNotNone(result.changes[0].error)
            self.assertFalse(source.exists())

    def test_recover_forward_after_target_freed(self) -> None:
        """目标腾空后可以把临时文件继续到新名。"""
        with TemporaryDirectory() as root:
            files, _, filesystem, transaction = self._setup(root)
            source = files / "a.txt"
            target = files / "b.txt"
            temporary = files / ".tmp"
            source.write_text("source", encoding="utf-8")
            target.write_text("occupied", encoding="utf-8")
            batch = self._batch(
                files,
                source,
                target,
                temporary,
                filesystem.stat(source),
            )
            result = transaction.execute(batch, Ledger(batches=(batch,)))
            target.unlink()
            recovered = transaction.recover(
                result,
                Ledger(batches=(result,)),
                direction="forward",
            )
            self.assertEqual(recovered.status, "applied")
            self.assertEqual(target.read_text(encoding="utf-8"), "source")
            self.assertFalse(temporary.exists())

    def test_recover_skips_change_without_target(self) -> None:
        """没有目标名的成员不参与收敛。"""
        with TemporaryDirectory() as root:
            files, _, _, transaction = self._setup(root)
            source = files / "a.txt"
            batch = Batch(
                id="batch",
                dir=files,
                direction="forward",
                status="running",
                updated=datetime(2024, 1, 2, tzinfo=timezone.utc),
                changes=(
                    Change(
                        source=source,
                        target=None,
                        temporary=None,
                        stamp=None,
                    ),
                ),
            )
            result = transaction.recover(
                batch,
                Ledger(batches=(batch,)),
                direction="backward",
            )
            self.assertEqual(result.status, "undone")
            self.assertIsNone(result.changes[0].error)

    def test_recover_missing_stamp_reports_error(self) -> None:
        """缺少快照的成员不能恢复。"""
        with TemporaryDirectory() as root:
            files, _, _, transaction = self._setup(root)
            source = files / "a.txt"
            batch = Batch(
                id="batch",
                dir=files,
                direction="forward",
                status="running",
                updated=datetime(2024, 1, 2, tzinfo=timezone.utc),
                changes=(
                    Change(
                        source=source,
                        target=files / "b.txt",
                        temporary=files / ".tmp",
                        stamp=None,
                    ),
                ),
            )
            result = transaction.recover(
                batch,
                Ledger(batches=(batch,)),
                direction="backward",
                dry_run=True,
            )
            self.assertIn("缺少文件快照", str(result.changes[0].error))

    def test_recover_dry_run_when_already_at_destination(self) -> None:
        """已停在目标端点时 dry_run 不报错也不移动。"""
        with TemporaryDirectory() as root:
            files, _, filesystem, transaction = self._setup(root)
            source = files / "a.txt"
            source.write_text("x", encoding="utf-8")
            batch = self._batch(
                files,
                source,
                files / "b.txt",
                files / ".tmp",
                filesystem.stat(source),
            )
            result = transaction.recover(
                batch,
                Ledger(batches=(batch,)),
                direction="backward",
                dry_run=True,
            )
            self.assertIsNone(result.changes[0].error)
            self.assertEqual(result.status, "running")
            self.assertTrue(source.exists())

    def test_recover_forward_move_failure_reports_error(self) -> None:
        """目标仍被占用时正向恢复保留错误和临时文件。"""
        with TemporaryDirectory() as root:
            files, _, filesystem, transaction = self._setup(root)
            source = files / "a.txt"
            target = files / "b.txt"
            temporary = files / ".tmp"
            source.write_text("source", encoding="utf-8")
            target.write_text("occupied", encoding="utf-8")
            batch = self._batch(
                files,
                source,
                target,
                temporary,
                filesystem.stat(source),
            )
            result = transaction.execute(batch, Ledger(batches=(batch,)))
            recovered = transaction.recover(
                result,
                Ledger(batches=(result,)),
                direction="forward",
            )
            self.assertEqual(recovered.status, "running")
            self.assertIsNotNone(recovered.changes[0].error)
            self.assertTrue(temporary.exists())


if __name__ == "__main__":
    unittest.main()
