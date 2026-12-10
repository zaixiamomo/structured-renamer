"""计划扫描、重新计划和文件状态失败。"""

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from sr.adapters.filesystem import LocalFileSystem
from sr.adapters.legacy import LegacyEngine, YamlCodec
from sr.application.planner import Planner
from sr.core.compilation.template import Delimiters
from tests.support.delimiters import TEST_DELIMITERS
from tests.support.fakes import EmptyExtenders

_RULE_TEXT = """
name: planner
parse:
  - template: "{category} - {index=digits} - {title}"
render:
  - template: '{index:zpad(3)}_{category}_{title:replace(" ", "_")}'
"""


class PlannerTest(unittest.TestCase):
    """验证扫描、排除、重新计划和快照失败。"""

    def _setup(self, root: str, files: dict[str, str]):
        """创建目录、规则文本和计划器。"""
        base = Path(root)
        files_dir = base / "files"
        files_dir.mkdir()
        for name, content in files.items():
            (files_dir / name).write_text(content, encoding="utf-8")
        rule_path = base / "rule.yaml"
        rule_path.write_text(_RULE_TEXT, encoding="utf-8")
        filesystem = LocalFileSystem()
        engine = LegacyEngine(
            YamlCodec(),
            extenders=EmptyExtenders(),
            delimiters=TEST_DELIMITERS,
        )
        planner = Planner(filesystem, engine)
        return files_dir, rule_path, filesystem, planner

    def test_max_workers_validated(self) -> None:
        """线程数必须是正整数。"""
        for workers in (0, -1, "1"):
            with self.subTest(workers=workers), self.assertRaises(ValueError):
                LegacyEngine(
                    YamlCodec(),
                    extenders=EmptyExtenders(),
                    delimiters=TEST_DELIMITERS,
                    max_workers=workers,
                )

    def test_configured_delimiters_used_for_compilation(self) -> None:
        """计划器把全局定界符传给规则编译。"""
        with TemporaryDirectory() as root:
            files = Path(root) / "files"
            files.mkdir()
            (files / "Alpha - 1 - Title.txt").write_text("x", encoding="utf-8")
            text = """
name: custom
parse:
  - template: "[category] - [index] - [title]"
render:
  - template: "[index]_[category]_[title]"
"""
            engine = LegacyEngine(
                YamlCodec(),
                extenders=EmptyExtenders(),
                delimiters=Delimiters("[", "]"),
            )
            planner = Planner(LocalFileSystem(), engine)
            batch = planner.plan(files, text, rule_path=None)
            self.assertEqual(batch.changes[0].target.name, "1_Alpha_Title.txt")

    def test_empty_directory_returns_empty_batch(self) -> None:
        """空目录生成没有成员的计划任务。"""
        with TemporaryDirectory() as root:
            files, rule_path, _, planner = self._setup(root, {})
            batch = planner.plan(files, _RULE_TEXT, rule_path=rule_path)
            self.assertEqual(batch.changes, ())
            self.assertEqual(batch.status, "planned")

    def test_rule_file_can_be_excluded(self) -> None:
        """排除项不进入扫描结果。"""
        with TemporaryDirectory() as root:
            files, _rule_path, _, planner = self._setup(
                root, {"Alpha - 1 - Title.txt": "x"}
            )
            inside = files / "rule.yaml"
            inside.write_text(_RULE_TEXT, encoding="utf-8")
            batch = planner.plan(
                files,
                _RULE_TEXT,
                rule_path=inside,
                excluded=(inside,),
            )
            self.assertEqual(
                [change.source.name for change in batch.changes],
                ["Alpha - 1 - Title.txt"],
            )
            self.assertEqual(
                batch.changes[0].target.name,
                "001_Alpha_Title.txt",
            )

    def test_stat_failure_is_recorded(self) -> None:
        """快照失败写回成员错误。"""
        with TemporaryDirectory() as root:
            files, rule_path, filesystem, planner = self._setup(
                root, {"Alpha - 1 - Title.txt": "x"}
            )
            with patch.object(filesystem, "stat", side_effect=OSError("stat fail")):
                batch = planner.plan(files, _RULE_TEXT, rule_path=rule_path)
            change = batch.changes[0]
            self.assertIsNone(change.stamp)
            self.assertIn("stat fail", str(change.error))

    def test_replan_keeps_applied_members(self) -> None:
        """重新计划只重算未执行成员。"""
        with TemporaryDirectory() as root:
            files, rule_path, _, planner = self._setup(
                root,
                {
                    "Alpha - 1 - A.txt": "a",
                    "Beta - 2 - B.txt": "b",
                },
            )
            planned = planner.plan(files, _RULE_TEXT, rule_path=rule_path)
            first = replace(planned.changes[0], applied=True)
            batch = replace(planned, changes=(first, planned.changes[1]))
            replanned = planner.replan(batch, _RULE_TEXT, answers=())
            self.assertIs(replanned.changes[0], first)
            self.assertTrue(replanned.changes[0].applied)
            self.assertEqual(replanned.status, "partial")
            self.assertIsNot(replanned.changes[1], planned.changes[1])


if __name__ == "__main__":
    unittest.main()
