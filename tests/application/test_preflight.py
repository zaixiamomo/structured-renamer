"""执行前名称校验和冲突检查。来源：README.md#适用范围。"""

import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.adapters.filesystem import LocalFileSystem
from sr.application.batch import Batch
from sr.application.change import Change
from sr.application.preflight import RenamePreflight


def _batch(changes: tuple[Change, ...], directory: Path | None = None) -> Batch:
    """构造任务。"""
    return Batch(
        id="preflight",
        dir=Path.cwd() if directory is None else directory,
        direction="forward",
        status="planned",
        updated=datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
        changes=changes,
    )


class NameValidationTest(unittest.TestCase):
    """验证 Windows 目标文件名校验。"""

    def _check(self, name: str) -> None:
        """调用名称校验。"""
        RenamePreflight(LocalFileSystem())._validate_name(name)

    def test_valid_names_accepted(self) -> None:
        """普通名称通过校验。"""
        for name in ("Alpha.txt", "Show - 01.mkv", "中文标题.ass", "a" * 255):
            with self.subTest(name=name):
                self._check(name)

    def test_invalid_names_rejected(self) -> None:
        """空名、路径、保留名和非法字符被拒绝。"""
        for name in (
            "",
            ".",
            "..",
            "trailing.",
            "trailing ",
            "CON",
            "CON.txt",
            "com1.mkv",
            "a/b.txt",
            "a:b.txt",
            "a\tb.txt",
            "a" * 256,
        ):
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "非法目标文件名"),
            ):
                self._check(name)

    @unittest.expectedFailure
    def test_long_chinese_name_is_valid_on_windows(self) -> None:
        """期望：Windows 只按 UTF-16 码元限制 255；现状额外按 UTF-8 字节拒绝。

        100 个汉字只有 100 个 UTF-16 码元，NTFS 允许；但 UTF-8 为 300 字节，
        当前实现会误判为非法。多平台字节限制需要按目标文件系统分别处理。
        """
        self._check("中" * 100)


class ConflictTest(unittest.TestCase):
    """验证目标冲突和源快照检查。"""

    def test_duplicate_targets_marked_failed(self) -> None:
        """批内相同目标名被标记为失败。"""
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as root:
            directory = Path(root)
            first = directory / "a.txt"
            second = directory / "b.txt"
            first.write_text("a", encoding="utf-8")
            second.write_text("b", encoding="utf-8")
            filesystem = LocalFileSystem()
            preflight = RenamePreflight(filesystem)
            target = directory / "same.txt"
            batch = _batch(
                (
                    Change(
                        source=first,
                        target=target,
                        temporary=None,
                        stamp=filesystem.stat(first),
                    ),
                    Change(
                        source=second,
                        target=target,
                        temporary=None,
                        stamp=filesystem.stat(second),
                    ),
                ),
                directory,
            )
            checked = preflight.check(batch, check_names=True)
            for change in checked.changes:
                self.assertIn("相同目标名", str(change.error))

    def test_missing_stamp_makes_change_non_movable(self) -> None:
        """没有文件快照的成员不进入可执行集合。"""
        root = Path.cwd()
        preflight = RenamePreflight(LocalFileSystem())
        batch = _batch(
            (
                Change(
                    source=root / "a.txt",
                    target=root / "b.txt",
                    temporary=None,
                    stamp=None,
                ),
            )
        )
        checked = preflight.check(batch, check_names=True)
        self.assertIsNone(checked.changes[0].error)
        self.assertFalse(checked.changes[0].can_move)

    def test_missing_target_rejected(self) -> None:
        """没有目标名时逐项失败。"""
        with TemporaryDirectory() as root:
            directory = Path(root)
            source = directory / "a.txt"
            source.write_text("a", encoding="utf-8")
            filesystem = LocalFileSystem()
            batch = _batch(
                (
                    Change(
                        source=source,
                        target=None,
                        temporary=None,
                        stamp=filesystem.stat(source),
                    ),
                ),
                directory,
            )
            checked = RenamePreflight(filesystem).check(batch, check_names=True)
            self.assertIn("没有目标名", str(checked.changes[0].error))

    def test_duplicate_sources_rejected(self) -> None:
        """同一入口出现两次时报重复。"""
        with TemporaryDirectory() as root:
            directory = Path(root)
            source = directory / "a.txt"
            source.write_text("a", encoding="utf-8")
            filesystem = LocalFileSystem()
            stamp = filesystem.stat(source)
            batch = _batch(
                (
                    Change(source, directory / "b.txt", None, stamp),
                    Change(source, directory / "c.txt", None, stamp),
                ),
                directory,
            )
            checked = RenamePreflight(filesystem).check(batch, check_names=True)
            for change in checked.changes:
                self.assertIn("文件入口重复", str(change.error))

    def test_occupied_target_rejected(self) -> None:
        """目标已被其他文件占用时拒绝执行。"""
        with TemporaryDirectory() as root:
            directory = Path(root)
            source = directory / "a.txt"
            target = directory / "b.txt"
            source.write_text("a", encoding="utf-8")
            target.write_text("b", encoding="utf-8")
            filesystem = LocalFileSystem()
            batch = _batch(
                (
                    Change(
                        source=source,
                        target=target,
                        temporary=None,
                        stamp=filesystem.stat(source),
                    ),
                ),
                directory,
            )
            checked = RenamePreflight(filesystem).check(batch, check_names=True)
            self.assertIn("目标已被占用", str(checked.changes[0].error))

    def test_swap_of_two_sources_is_allowed(self) -> None:
        """互相交换名称不算目标冲突。"""
        with TemporaryDirectory() as root:
            directory = Path(root)
            first = directory / "a.txt"
            second = directory / "b.txt"
            first.write_text("a", encoding="utf-8")
            second.write_text("b", encoding="utf-8")
            filesystem = LocalFileSystem()
            batch = _batch(
                (
                    Change(first, second, None, filesystem.stat(first)),
                    Change(second, first, None, filesystem.stat(second)),
                ),
                directory,
            )
            checked = RenamePreflight(filesystem).check(batch, check_names=True)
            self.assertTrue(all(change.error is None for change in checked.changes))

    def test_chain_blocking_propagates(self) -> None:
        """目标被占用后沿改名链向前传播阻塞。"""
        with TemporaryDirectory() as root:
            directory = Path(root)
            first = directory / "a.txt"
            second = directory / "b.txt"
            third = directory / "c.txt"
            occupied = directory / "d.txt"
            for path in (first, second, third, occupied):
                path.write_text(path.name, encoding="utf-8")
            filesystem = LocalFileSystem()
            batch = _batch(
                (
                    Change(first, second, None, filesystem.stat(first)),
                    Change(second, third, None, filesystem.stat(second)),
                    Change(third, occupied, None, filesystem.stat(third)),
                ),
                directory,
            )
            checked = RenamePreflight(filesystem).check(batch, check_names=True)
            for change in checked.changes:
                self.assertIn("目标已被占用", str(change.error))

    def test_stale_source_rejected(self) -> None:
        """计划后源文件变化时拒绝执行。"""
        with TemporaryDirectory() as root:
            directory = Path(root)
            source = directory / "a.txt"
            source.write_text("a", encoding="utf-8")
            filesystem = LocalFileSystem()
            stamp = filesystem.stat(source)
            source.write_text("changed", encoding="utf-8")
            batch = _batch(
                (
                    Change(
                        source=source,
                        target=directory / "b.txt",
                        temporary=None,
                        stamp=stamp,
                    ),
                ),
                directory,
            )
            checked = RenamePreflight(filesystem).check(batch, check_names=True)
            self.assertIn("源文件已变化", str(checked.changes[0].error))


if __name__ == "__main__":
    unittest.main()
