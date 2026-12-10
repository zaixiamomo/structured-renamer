"""计划、执行、撤销、重做与安全约束。来源：README.md 和 docs/core-architecture.md。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.adapters.filesystem import LocalFileSystem
from sr.adapters.legacy import YamlCodec
from sr.adapters.state_codec import StateCodec
from sr.adapters.state_store import LocalStateStore
from sr.application.answer import Answer
from sr.application.service import RenameService
from tests.support.delimiters import TEST_DELIMITERS
from tests.support.fakes import EmptyExtenders, legacy_service
from tests.support.harness import snapshot_tree

_RULE = """
name: lifecycle
parse:
  - template: "{category} - {index=digits} - {title}"
render:
  - template: '{index:zpad(3)}_{category}_{title:replace(" ", "_")}'
"""


class LifecycleTest(unittest.TestCase):
    """验证任务生命周期和文件安全不变量。"""

    def _setup(
        self,
        root: str,
        files: dict[str, str],
        rule: str = _RULE,
    ) -> tuple[Path, Path, Path, RenameService]:
        """创建隔离的文件目录、状态目录和服务。"""
        base = Path(root)
        files_dir = base / "files"
        state_dir = base / "state"
        files_dir.mkdir()
        state_dir.mkdir()
        for name, content in files.items():
            (files_dir / name).write_text(content, encoding="utf-8")
        rule_path = base / "rule.yaml"
        rule_path.write_text(rule, encoding="utf-8")
        service = legacy_service(
            LocalFileSystem(),
            YamlCodec(),
            LocalStateStore(state_dir, StateCodec()),
            extenders=EmptyExtenders(),
            delimiters=TEST_DELIMITERS,
        )
        return base, files_dir, rule_path, service

    def test_plan_does_not_touch_files(self) -> None:
        """计划只生成任务，不移动或修改文件。"""
        with TemporaryDirectory() as root:
            _, files_dir, rule_path, service = self._setup(
                root,
                {"Alpha - 1 - Sample A.txt": "a"},
            )
            before = snapshot_tree(files_dir)
            batch = service.plan(files_dir, rule_path)
            self.assertEqual(snapshot_tree(files_dir), before)
            self.assertEqual(len(batch.changes), 1)
            self.assertEqual(batch.changes[0].target.name, "001_Alpha_Sample_A.txt")

    def test_apply_undo_redo_round_trip(self) -> None:
        """执行、撤销、重做恢复同一组路径和内容。"""
        with TemporaryDirectory() as root:
            _, files_dir, rule_path, service = self._setup(
                root,
                {
                    "Alpha - 1 - Sample A.txt": "alpha",
                    "Beta - 2 - Sample B.txt": "beta",
                },
            )
            before = snapshot_tree(files_dir)
            planned = service.plan(files_dir, rule_path)
            applied = service.apply(planned.short_id)
            after_apply = snapshot_tree(files_dir)
            self.assertEqual(applied.counts().applied, 2)
            self.assertNotEqual(after_apply, before)
            self.assertEqual(
                set(after_apply),
                {"001_Alpha_Sample_A.txt", "002_Beta_Sample_B.txt"},
            )

            service.undo(planned.short_id)
            self.assertEqual(snapshot_tree(files_dir), before)

            service.redo(planned.short_id)
            self.assertEqual(snapshot_tree(files_dir), after_apply)

    def test_partial_apply_keeps_blocked_file(self) -> None:
        """可执行文件先改名，阻断文件保持原名。"""
        rule = """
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
        with TemporaryDirectory() as root:
            _, files_dir, rule_path, service = self._setup(
                root,
                {
                    "Good - 01.txt": "good",
                    "Bad - 02.txt": "bad",
                },
                rule,
            )
            planned = service.plan(files_dir, rule_path)
            self.assertEqual(planned.counts().blocked, 2)
            good = next(
                change
                for change in planned.changes
                if change.source.name == "Good - 01.txt"
            )
            service.edit(
                planned.short_id,
                (
                    Answer(
                        subject=str(good.source),
                        field="year",
                        value="2024",
                    ),
                ),
            )
            applied = service.apply(planned.short_id)
            self.assertEqual(applied.counts().applied, 1)
            self.assertEqual(applied.counts().blocked, 1)
            self.assertTrue((files_dir / "Good-2024.txt").exists())
            self.assertTrue((files_dir / "Bad - 02.txt").exists())

    def test_collision_is_rejected_before_moving(self) -> None:
        """多个文件生成相同目标名时全部拒绝执行。"""
        rule = """
name: collision
parse:
  - template: "{title} [{tag}]"
render:
  - template: "{title}"
"""
        with TemporaryDirectory() as root:
            _, files_dir, rule_path, service = self._setup(
                root,
                {
                    "Show [A].txt": "a",
                    "Show [B].txt": "b",
                },
                rule,
            )
            before = snapshot_tree(files_dir)
            planned = service.plan(files_dir, rule_path)
            self.assertEqual(planned.counts().failed, 2)
            applied = service.apply(planned.short_id)
            self.assertEqual(applied.counts().applied, 0)
            self.assertEqual(snapshot_tree(files_dir), before)

    def test_swap_uses_temporary_paths(self) -> None:
        """两个文件互换名称时先经临时路径，不互相覆盖。"""
        rule = """
name: swap
parse:
  - template: "{index=digits}"
render:
  - template: "002"
    condition: 'index == "001"'
  - template: "001"
    condition: 'index == "002"'
"""
        with TemporaryDirectory() as root:
            _, files_dir, rule_path, service = self._setup(
                root,
                {
                    "001.txt": "one",
                    "002.txt": "two",
                },
                rule,
            )
            planned = service.plan(files_dir, rule_path)
            applied = service.apply(planned.short_id)
            self.assertEqual(applied.counts().applied, 2)
            self.assertEqual((files_dir / "002.txt").read_text(encoding="utf-8"), "one")
            self.assertEqual((files_dir / "001.txt").read_text(encoding="utf-8"), "two")
            service.undo(planned.short_id)
            self.assertEqual((files_dir / "001.txt").read_text(encoding="utf-8"), "one")
            self.assertEqual((files_dir / "002.txt").read_text(encoding="utf-8"), "two")

    def test_source_change_after_plan_is_rejected(self) -> None:
        """计划后源文件变化时拒绝执行。"""
        with TemporaryDirectory() as root:
            _, files_dir, rule_path, service = self._setup(
                root,
                {"Alpha - 1 - Title.txt": "before"},
            )
            planned = service.plan(files_dir, rule_path)
            (files_dir / "Alpha - 1 - Title.txt").write_text(
                "changed content", encoding="utf-8"
            )
            before = snapshot_tree(files_dir)
            applied = service.apply(planned.short_id)
            self.assertEqual(applied.counts().applied, 0)
            self.assertEqual(applied.counts().failed, 1)
            self.assertEqual(snapshot_tree(files_dir), before)

    def test_reserved_windows_name_is_rejected(self) -> None:
        """保留设备名在计划阶段就标记为非法目标。"""
        rule = """
name: reserved
parse:
  - template: "{title}"
render:
  - template: "CON"
"""
        with TemporaryDirectory() as root:
            _, files_dir, rule_path, service = self._setup(
                root,
                {"Alpha.txt": "a"},
                rule,
            )
            planned = service.plan(files_dir, rule_path)
            self.assertEqual(planned.counts().failed, 1)
            self.assertIn("非法目标文件名", str(planned.changes[0].error))

    def test_suffix_rules_follow_documentation(self) -> None:
        """普通后缀保留，多段后缀只保留最后一段。"""
        with TemporaryDirectory() as root:
            _, files_dir, rule_path, service = self._setup(
                root,
                {
                    "Alpha - 1 - Sample A.mkv": "a",
                    "Alpha - 2 - Sample B.tar.gz": "b",
                },
                _RULE,
            )
            planned = service.plan(files_dir, rule_path)
            targets = {
                change.source.name: (
                    change.target.name if change.target is not None else None
                )
                for change in planned.changes
            }
            self.assertEqual(
                targets["Alpha - 1 - Sample A.mkv"], "001_Alpha_Sample_A.mkv"
            )
            self.assertEqual(
                targets["Alpha - 2 - Sample B.tar.gz"],
                "002_Alpha_Sample_B.tar.gz",
            )

    def test_no_suffix_file_keeps_name(self) -> None:
        """无后缀文件按主体渲染，不额外补点。"""
        rule = """
name: plain
parse:
  - template: "{title}"
render:
  - template: "{title}"
"""
        with TemporaryDirectory() as root:
            _, files_dir, rule_path, service = self._setup(
                root,
                {".env": "c"},
                rule,
            )
            planned = service.plan(files_dir, rule_path)
            change = planned.changes[0]
            self.assertEqual(change.target.name, ".env")
            self.assertTrue(change.unchanged)
            self.assertFalse(change.can_move)


if __name__ == "__main__":
    unittest.main()
