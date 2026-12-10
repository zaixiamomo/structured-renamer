"""应用服务的查询、编辑、丢弃和错误分支。"""

import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.adapters.filesystem import LocalFileSystem
from sr.adapters.legacy import YamlCodec
from sr.adapters.state_codec import StateCodec
from sr.adapters.state_store import LocalStateStore
from sr.application.answer import Answer
from sr.application.batch import Batch
from sr.application.errors import ApplicationError, UnfinishedBatchError
from sr.application.ledger import Ledger
from sr.application.service import RenameService
from tests.support.delimiters import TEST_DELIMITERS
from tests.support.fakes import EmptyExtenders, legacy_service
from tests.support.harness import snapshot_tree

_RULE = """
name: service
parse:
  - template: "{category} - {index=digits} - {title}"
render:
  - template: '{index:zpad(3)}_{category}_{title:replace(" ", "_")}'
"""

_PARTIAL_RULE = """
name: partial
parse:
  - template: "{title} - {index=digits}"
render:
  - template: "{title}-{year}"
fields:
  year:
    allowed: [human]
    required: [human]
"""


class ServiceTest(unittest.TestCase):
    """验证服务层的任务查询和状态约束。"""

    def _setup(
        self,
        root: str,
        files: dict[str, str],
        rule: str = _RULE,
        *,
        state_inside: bool = False,
    ) -> tuple[Path, Path, RenameService, LocalStateStore]:
        """创建隔离目录、规则和服务。"""
        base = Path(root)
        files_dir = base / "files"
        files_dir.mkdir()
        state_dir = files_dir / "state" if state_inside else base / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (files_dir / name).write_text(content, encoding="utf-8")
        rule_path = base / "rule.yaml"
        rule_path.write_text(rule, encoding="utf-8")
        store = LocalStateStore(state_dir, StateCodec())
        service = legacy_service(
            LocalFileSystem(),
            YamlCodec(),
            store,
            extenders=EmptyExtenders(),
            delimiters=TEST_DELIMITERS,
        )
        return files_dir, rule_path, service, store

    def _running_batch(self, directory: Path, batch_id: str) -> Batch:
        """构造一个未完成任务。"""
        return Batch(
            id=batch_id,
            dir=directory,
            direction="forward",
            status="running",
            updated=datetime(2024, 1, 2, tzinfo=timezone.utc),
            changes=(),
        )

    def test_find_batch_by_id_and_prefix(self) -> None:
        """完整标识和唯一前缀都能查询。"""
        with TemporaryDirectory() as root:
            files, rule, service, _ = self._setup(root, {"Alpha - 1 - Title.txt": "x"})
            planned = service.plan(files, rule)
            self.assertEqual(service.find_batch(planned.id).id, planned.id)
            self.assertEqual(service.find_batch(planned.short_id).id, planned.id)
            with self.assertRaisesRegex(ApplicationError, "任务不存在"):
                service.find_batch("missing")

    def test_history_empty_and_filtered(self) -> None:
        """历史为空时返回空元组，按目录过滤。"""
        with TemporaryDirectory() as root:
            files, rule, service, _ = self._setup(root, {"Alpha - 1 - Title.txt": "x"})
            self.assertEqual(service.history(), ())
            first = service.plan(files, rule)
            self.assertEqual(len(service.history(files)), 1)
            self.assertEqual(service.history(files)[0].batch.id, first.id)
            self.assertEqual(service.history(Path(root) / "other"), ())

    def test_discard_planned_removes_task(self) -> None:
        """丢弃计划任务后历史为空。"""
        with TemporaryDirectory() as root:
            files, rule, service, _ = self._setup(root, {"Alpha - 1 - Title.txt": "x"})
            planned = service.plan(files, rule)
            service.discard(planned.id)
            self.assertEqual(service.history(files), ())
            with self.assertRaisesRegex(ApplicationError, "任务不存在"):
                service.find_batch(planned.id)

    def test_discard_applied_rejected(self) -> None:
        """已执行任务不能直接丢弃。"""
        with TemporaryDirectory() as root:
            files, rule, service, _ = self._setup(root, {"Alpha - 1 - Title.txt": "x"})
            planned = service.plan(files, rule)
            service.apply(planned.id)
            with self.assertRaisesRegex(ApplicationError, "已执行"):
                service.discard(planned.id)

    def test_undo_planned_rejected(self) -> None:
        """未执行任务不能撤销。"""
        with TemporaryDirectory() as root:
            files, rule, service, _ = self._setup(root, {"Alpha - 1 - Title.txt": "x"})
            planned = service.plan(files, rule)
            with self.assertRaisesRegex(ApplicationError, "不能撤销"):
                service.undo(planned.id)

    def test_redo_without_undo_rejected(self) -> None:
        """未撤销任务不能重做。"""
        with TemporaryDirectory() as root:
            files, rule, service, _ = self._setup(root, {"Alpha - 1 - Title.txt": "x"})
            planned = service.plan(files, rule)
            service.apply(planned.id)
            with self.assertRaisesRegex(ApplicationError, "不能重做"):
                service.redo(planned.id)

    def test_edit_applied_answer_rejected(self) -> None:
        """部分执行后不能再修改已执行文件的决策。"""
        with TemporaryDirectory() as root:
            files, rule, service, _ = self._setup(
                root,
                {"Good - 01.txt": "good", "Bad - 02.txt": "bad"},
                _PARTIAL_RULE,
            )
            planned = service.plan(files, rule)
            good = next(
                change
                for change in planned.changes
                if change.source.name == "Good - 01.txt"
            )
            service.edit(
                planned.id,
                (Answer(subject=str(good.source), field="year", value="2024"),),
            )
            service.apply(planned.id)
            with self.assertRaisesRegex(ApplicationError, "已执行文件的决策"):
                service.edit(
                    planned.id,
                    (
                        Answer(
                            subject=str(good.source),
                            field="year",
                            value="2025",
                        ),
                    ),
                )

    def test_edit_missing_rule_snapshot_rejected(self) -> None:
        """缺少规则快照时不能重新计划。"""
        with TemporaryDirectory() as root:
            files, rule, service, store = self._setup(
                root, {"Alpha - 1 - Title.txt": "x"}
            )
            planned = service.plan(files, rule)
            broken = replace(planned, rule_text="")
            with store.lock():
                store.save(Ledger(batches=(broken,)))
            with self.assertRaisesRegex(ApplicationError, "缺少规则快照"):
                service.edit(broken.id, ())

    def test_apply_blocked_only_keeps_files(self) -> None:
        """只有阻断项时执行不移动文件。"""
        with TemporaryDirectory() as root:
            files, rule, service, _ = self._setup(
                root,
                {"Bad - 02.txt": "bad"},
                _PARTIAL_RULE,
            )
            before = snapshot_tree(files)
            planned = service.plan(files, rule)
            applied = service.apply(planned.id)
            self.assertEqual(applied.counts().applied, 0)
            self.assertEqual(applied.counts().blocked, 1)
            self.assertEqual(snapshot_tree(files), before)

    def test_plan_rejects_running_batch(self) -> None:
        """存在未完成任务时拒绝计划。"""
        with TemporaryDirectory() as root:
            files, rule, service, store = self._setup(
                root, {"Alpha - 1 - Title.txt": "x"}
            )
            running = self._running_batch(files, "running")
            with store.lock():
                store.save(Ledger(batches=(running,)))
            with self.assertRaises(UnfinishedBatchError):
                service.plan(files, rule)

    def test_apply_rejects_other_running_batch(self) -> None:
        """存在其他未完成任务时拒绝执行。"""
        with TemporaryDirectory() as root:
            files, rule, service, store = self._setup(
                root, {"Alpha - 1 - Title.txt": "x"}
            )
            planned = service.plan(files, rule)
            running = self._running_batch(files, "running")
            with store.lock():
                store.save(Ledger(batches=(running, planned)))
            with self.assertRaises(UnfinishedBatchError):
                service.apply(planned.id)

    def test_plan_rejects_state_inside_scan(self) -> None:
        """状态目录位于扫描目录内时拒绝计划。"""
        with TemporaryDirectory() as root:
            files, rule, service, _ = self._setup(
                root,
                {"Alpha - 1 - Title.txt": "x"},
                state_inside=True,
            )
            with self.assertRaisesRegex(ApplicationError, "不能放在待改名目录内"):
                service.plan(files, rule)

    def test_history_redoable_after_undo(self) -> None:
        """撤销后历史标记可重做，重做后恢复。"""
        with TemporaryDirectory() as root:
            files, rule, service, _ = self._setup(root, {"Alpha - 1 - Title.txt": "x"})
            planned = service.plan(files, rule)
            service.apply(planned.id)
            service.undo(planned.id)
            (entry,) = service.history(files)
            self.assertTrue(entry.redoable)
            service.redo(planned.id)
            (entry,) = service.history(files)
            self.assertFalse(entry.redoable)

    def test_discard_undone_allowed(self) -> None:
        """已撤销任务可以丢弃。"""
        with TemporaryDirectory() as root:
            files, rule, service, _ = self._setup(root, {"Alpha - 1 - Title.txt": "x"})
            planned = service.plan(files, rule)
            service.apply(planned.id)
            service.undo(planned.id)
            service.discard(planned.id)
            self.assertEqual(service.history(files), ())

    def test_plan_accepts_rule_object(self) -> None:
        """直接传入 Rule 对象时保存编码后的规则快照。"""
        with TemporaryDirectory() as root:
            files, _, service, _ = self._setup(root, {"Alpha - 1 - Title.txt": "x"})
            rule = YamlCodec().decode(_RULE)
            batch = service.plan(files, rule)
            self.assertIsNone(batch.rule_path)
            self.assertIn("name: service", batch.rule_text)

    def test_discard_applied_member_rejected(self) -> None:
        """即使任务状态是已撤销，已执行成员也不能直接丢弃。"""
        with TemporaryDirectory() as root:
            files, rule, service, store = self._setup(
                root, {"Alpha - 1 - Title.txt": "x"}
            )
            planned = service.plan(files, rule)
            applied = replace(planned.changes[0], applied=True)
            batch = replace(planned, changes=(applied,), status="undone")
            with store.lock():
                store.save(Ledger(batches=(batch,)))
            with self.assertRaisesRegex(ApplicationError, "已执行"):
                service.discard(batch.id)

    def test_redo_without_movable_returns_status(self) -> None:
        """没有可执行成员时重做只更新状态。"""
        with TemporaryDirectory() as root:
            files, _, service, store = self._setup(root, {})
            batch = Batch(
                id="empty",
                dir=files,
                direction="backward",
                status="undone",
                updated=datetime(2024, 1, 2, tzinfo=timezone.utc),
                changes=(),
            )
            with store.lock():
                store.save(Ledger(batches=(batch,)))
            result = service.redo(batch.id)
            self.assertEqual(result.status, "applied")

    def test_undo_partial_without_applied_rejected(self) -> None:
        """部分完成但没有已执行成员时不能撤销。"""
        with TemporaryDirectory() as root:
            files, _, service, store = self._setup(root, {})
            batch = Batch(
                id="partial",
                dir=files,
                direction="forward",
                status="partial",
                updated=datetime(2024, 1, 2, tzinfo=timezone.utc),
                changes=(),
            )
            with store.lock():
                store.save(Ledger(batches=(batch,)))
            with self.assertRaisesRegex(ApplicationError, "没有已执行项"):
                service.undo(batch.id)


if __name__ == "__main__":
    unittest.main()
