"""本地文件系统适配器的扫描、快照和原子改名。"""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.adapters.filesystem import LocalFileSystem


class FileSystemTest(unittest.TestCase):
    """验证文件系统端口的真实实现。"""

    def test_normalize_returns_absolute_path(self) -> None:
        """相对路径规范为绝对路径。"""
        normalized = LocalFileSystem().normalize(Path("a.txt"))
        self.assertTrue(normalized.is_absolute())

    def test_resolve_rejects_file(self) -> None:
        """目录解析拒绝普通文件。"""
        with TemporaryDirectory() as root:
            path = Path(root) / "a.txt"
            path.write_text("x", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "必须是普通目录"):
                LocalFileSystem().resolve(path)

    def test_read_strips_bom(self) -> None:
        """读取 UTF-8 文本时去掉 BOM。"""
        with TemporaryDirectory() as root:
            path = Path(root) / "a.txt"
            path.write_bytes("\ufeffhello".encode("utf-8"))
            self.assertEqual(LocalFileSystem().read(path), "hello")

    def test_is_file_and_exists(self) -> None:
        """区分普通文件与不存在的路径。"""
        with TemporaryDirectory() as root:
            filesystem = LocalFileSystem()
            path = Path(root) / "a.txt"
            path.write_text("x", encoding="utf-8")
            self.assertTrue(filesystem.is_file(path))
            self.assertTrue(filesystem.exists(path))
            self.assertFalse(filesystem.is_file(Path(root) / "missing.txt"))
            self.assertFalse(filesystem.exists(Path(root) / "missing.txt"))

    def test_stat_returns_snapshot(self) -> None:
        """文件快照包含大小和修改时间。"""
        with TemporaryDirectory() as root:
            path = Path(root) / "a.txt"
            path.write_text("hello", encoding="utf-8")
            stamp = LocalFileSystem().stat(path)
            self.assertEqual(stamp.size, 5)
            self.assertGreater(stamp.modified_ns, 0)
            self.assertEqual(len(stamp.parent), 2)
            self.assertEqual(len(stamp.file), 2)

    def test_stat_rejects_directory(self) -> None:
        """目录不能作为文件快照读取。"""
        with (
            TemporaryDirectory() as root,
            self.assertRaisesRegex(ValueError, "必须是普通文件"),
        ):
            LocalFileSystem().stat(Path(root))

    def test_key_is_stable_and_distinguishes_names(self) -> None:
        """同一路径键稳定，不同名称键不同。"""
        with TemporaryDirectory() as root:
            filesystem = LocalFileSystem()
            first = Path(root) / "a.txt"
            second = Path(root) / "b.txt"
            self.assertEqual(filesystem.key(first), filesystem.key(first))
            self.assertNotEqual(filesystem.key(first), filesystem.key(second))

    def test_scan_recursive_sorted_and_excludes(self) -> None:
        """扫描递归、按路径排序并排除规则文件。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            (base / "b.txt").write_text("b", encoding="utf-8")
            (base / "a.txt").write_text("a", encoding="utf-8")
            sub = base / "sub"
            sub.mkdir()
            (sub / "c.txt").write_text("c", encoding="utf-8")
            filesystem = LocalFileSystem()
            found = filesystem.scan(base, (base / "b.txt",))
            self.assertEqual(
                [path.name for path in found],
                ["a.txt", "c.txt"],
            )

    def test_scan_rejects_file_directory(self) -> None:
        """扫描起点必须是目录。"""
        with TemporaryDirectory() as root:
            path = Path(root) / "a.txt"
            path.write_text("x", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "必须是普通目录"):
                LocalFileSystem().scan(path, ())

    def test_scan_skips_symlink(self) -> None:
        """扫描跳过符号链接。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            target = base / "a.txt"
            target.write_text("x", encoding="utf-8")
            link = base / "link.txt"
            try:
                os.symlink(target, link)
            except OSError as exc:
                self.skipTest(f"当前环境不能创建符号链接：{exc}")
            found = LocalFileSystem().scan(base, ())
            self.assertEqual([path.name for path in found], ["a.txt"])

    def test_rename_moves_file(self) -> None:
        """同目录改名成功。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            source = base / "a.txt"
            target = base / "b.txt"
            source.write_text("x", encoding="utf-8")
            LocalFileSystem().rename(source, target)
            self.assertFalse(source.exists())
            self.assertEqual(target.read_text(encoding="utf-8"), "x")

    def test_rename_rejects_cross_directory(self) -> None:
        """跨目录改名被拒绝。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            source = base / "a.txt"
            source.write_text("x", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "只允许同目录改名"):
                LocalFileSystem().rename(source, base / "sub" / "b.txt")

    def test_rename_does_not_overwrite(self) -> None:
        """目标存在时不覆盖。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            source = base / "a.txt"
            target = base / "b.txt"
            source.write_text("a", encoding="utf-8")
            target.write_text("b", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                LocalFileSystem().rename(source, target)
            self.assertEqual(target.read_text(encoding="utf-8"), "b")


if __name__ == "__main__":
    unittest.main()
