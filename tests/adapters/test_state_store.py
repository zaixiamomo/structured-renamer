"""本地状态存储的锁、原子保存和损坏输入。"""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from sr.adapters.state_codec import StateCodec
from sr.adapters.state_store import LocalStateStore
from sr.application.errors import ApplicationError
from sr.application.ledger import Ledger


class StateStoreTest(unittest.TestCase):
    """验证状态目录约束和读写行为。"""

    def _store(self, root: Path) -> LocalStateStore:
        """构造状态目录为 root/state 的存储。"""
        directory = root / "state"
        directory.mkdir(parents=True, exist_ok=True)
        return LocalStateStore(directory, StateCodec())

    def test_validate_target_rejects_state_inside_scan(self) -> None:
        """状态目录不能落在扫描目录内。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            (base / "files").mkdir()
            store = self._store(base)
            with self.assertRaisesRegex(ApplicationError, "不能放在待改名目录内"):
                store.validate_target(base)

    def test_validate_target_accepts_sibling(self) -> None:
        """兄弟目录可以使用。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            (base / "files").mkdir()
            self._store(base).validate_target(base / "files")

    def test_load_missing_returns_empty_ledger(self) -> None:
        """没有状态文件时返回空账本。"""
        with TemporaryDirectory() as root:
            store = self._store(Path(root))
            self.assertEqual(store.load(), Ledger())

    def test_save_and_load_round_trip(self) -> None:
        """保存后可以重新读取。"""
        with TemporaryDirectory() as root:
            store = self._store(Path(root))
            store.save(Ledger())
            self.assertEqual(store.load(), Ledger())

    def test_corrupted_state_rejected(self) -> None:
        """损坏的状态文件转换为应用错误。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            store = self._store(base)
            store.directory.mkdir(parents=True, exist_ok=True)
            (store.directory / "state.json").write_text("not json", encoding="utf-8")
            with self.assertRaisesRegex(ApplicationError, "状态文件损坏"):
                store.load()

    def test_save_is_atomic_on_replace_failure(self) -> None:
        """替换失败时保留原状态且不留下临时文件。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            store = self._store(base)
            store.save(Ledger())
            original = (store.directory / "state.json").read_text(encoding="utf-8")
            with (
                patch("sr.adapters.state_store.os.replace", side_effect=OSError("x")),
                self.assertRaises(OSError),
            ):
                store.save(Ledger())
            self.assertEqual(
                (store.directory / "state.json").read_text(encoding="utf-8"),
                original,
            )
            self.assertEqual(list(store.directory.glob(".state-*.tmp")), [])

    def test_save_leaves_no_temporary_file(self) -> None:
        """成功保存后没有残留临时文件。"""
        with TemporaryDirectory() as root:
            store = self._store(Path(root))
            store.save(Ledger())
            self.assertEqual(list(store.directory.glob(".state-*.tmp")), [])

    def test_lock_creates_lock_file(self) -> None:
        """获取锁时创建状态目录和锁文件。"""
        with TemporaryDirectory() as root:
            store = self._store(Path(root))
            with store.lock():
                self.assertTrue((store.directory / "state.lock").exists())

    @unittest.skipUnless(os.name == "nt", "Windows 文件锁才支持该断言")
    def test_nested_lock_rejected(self) -> None:
        """同一进程重复获取全局锁时报应用错误。"""
        with TemporaryDirectory() as root:
            store = self._store(Path(root))
            with (
                store.lock(),
                self.assertRaisesRegex(ApplicationError, "另一个 sr 命令"),
            ):
                store.lock().__enter__()


if __name__ == "__main__":
    unittest.main()
