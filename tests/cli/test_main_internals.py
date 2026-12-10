"""CLI 内部辅助：输出、颜色、退出码和编辑器流程。"""

import contextlib
import io
import json
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from sr.application.batch import Batch
from sr.application.change import Change, FileStamp
from sr.application.errors import UnfinishedBatchError
from sr.application.gap import make_gap
from sr.application.ledger import HistoryEntry
from sr.cli.editor import EditorError
from sr.cli.main import (
    _pick_task,
    _require_task,
    _task_exit_code,
    _undo_exit_code,
    _use_color,
    _write,
    main,
)

_STAMP = FileStamp(parent=(1, 1), file=(2, 2), size=1, modified_ns=1)
_ROOT = Path.cwd()
_STATUS_LABELS = ""


def _run(argv: list[str]) -> tuple[int, str, str]:
    """执行一次 CLI。"""
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


def _batch(
    changes: tuple[Change, ...] = (),
    *,
    status: str = "planned",
    batch_id: str = "abcdef123456",
) -> Batch:
    """构造测试任务。"""
    return Batch(
        id=batch_id,
        dir=_ROOT,
        direction="forward",
        status=status,
        updated=datetime(2024, 1, 2, tzinfo=timezone.utc),
        changes=changes,
    )


class OutputHelperTest(unittest.TestCase):
    """验证输出流编码和颜色判断。"""

    def test_write_escapes_unencodable_text(self) -> None:
        """目标编码不能表示字符时使用反斜杠转义。"""
        buffer = io.BytesIO()
        stream = io.TextIOWrapper(buffer, encoding="ascii")
        _write("中", stream)
        stream.flush()
        self.assertIn(b"\\u4e2d", buffer.getvalue())
        stream.detach()

    def test_write_ignores_empty_text(self) -> None:
        """空文本不写出换行。"""
        stream = io.StringIO()
        _write("", stream)
        self.assertEqual(stream.getvalue(), "")

    def test_use_color_false_for_non_tty(self) -> None:
        """非终端不启用颜色。"""
        self.assertFalse(_use_color(io.StringIO()))

    def test_use_color_false_for_dumb_terminal(self) -> None:
        """TERM=dumb 关闭颜色。"""

        class _Tty(io.StringIO):
            def isatty(self) -> bool:
                return True

        with patch.dict(os.environ, {"TERM": "dumb"}):
            self.assertFalse(_use_color(_Tty()))


class ExitCodeTest(unittest.TestCase):
    """验证任务和撤销退出码。"""

    def test_task_exit_codes(self) -> None:
        """中断、失败、阻断和成功分别返回 1/1/3/0。"""
        running = _batch(status="running")
        self.assertEqual(_task_exit_code(running), 1)
        failed = _batch(
            (
                Change(
                    _ROOT / "a.txt", _ROOT / "b.txt", None, _STAMP, error=ValueError()
                ),
            )
        )
        self.assertEqual(_task_exit_code(failed), 1)
        gap = make_gap(subject=str(_ROOT / "a.txt"), field="title", code="missing")
        blocked = _batch(
            (Change(_ROOT / "a.txt", _ROOT / "b.txt", None, _STAMP, gaps=(gap,)),)
        )
        self.assertEqual(_task_exit_code(blocked), 3)
        ready = _batch((Change(_ROOT / "a.txt", _ROOT / "b.txt", None, _STAMP),))
        self.assertEqual(_task_exit_code(ready), 0)

    def test_undo_exit_codes(self) -> None:
        """撤销只把中断和失败视为错误。"""
        self.assertEqual(_undo_exit_code(_batch(status="running")), 1)
        failed = _batch(
            (
                Change(
                    _ROOT / "a.txt", _ROOT / "b.txt", None, _STAMP, error=ValueError()
                ),
            )
        )
        self.assertEqual(_undo_exit_code(failed), 1)
        self.assertEqual(_undo_exit_code(_batch()), 0)


class _Service:
    """提供固定历史的服务替身。"""

    def __init__(self, entries: tuple[HistoryEntry, ...]) -> None:
        """保存历史。"""
        self._entries = entries

    def history(self, directory=None):
        """返回固定历史。"""
        return self._entries


class TaskPickTest(unittest.TestCase):
    """验证省略任务标识时的选择规则。"""

    def test_pick_task_filters_status_and_redoable(self) -> None:
        """按状态和可重做标记选择最新任务。"""
        planned = HistoryEntry(_batch(status="planned", batch_id="planned"), False)
        undone = HistoryEntry(_batch(status="undone", batch_id="undone"), True)
        service = _Service((planned, undone))
        self.assertEqual(
            _pick_task(service, _ROOT, ("planned",)),
            "planned",
        )
        self.assertEqual(
            _pick_task(service, _ROOT, redoable=True),
            "undone",
        )
        self.assertIsNone(_pick_task(service, _ROOT, ("running",)))

    def test_require_task_without_candidates_rejected(self) -> None:
        """没有可用任务时给出应用错误。"""
        with self.assertRaisesRegex(Exception, "没有可用任务"):
            _require_task(_Service(()), None, None)


class MainErrorTest(unittest.TestCase):
    """验证 CLI 顶层异常边界。"""

    def test_unexpected_exception_returns_one(self) -> None:
        """未预期异常转换为红色错误并返回 1。"""
        with patch("sr.bootstrap.assemble_application", side_effect=ValueError("boom")):
            code, stdout, stderr = _run(["list"])
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("错误：boom", stderr)

    def test_unfinished_batch_returns_one(self) -> None:
        """未完成任务给出恢复提示并返回 1。"""
        running = _batch(status="running")

        class _UnfinishedService(_Service):
            def history(self, directory=None):
                raise UnfinishedBatchError(running)

        with patch(
            "sr.bootstrap.assemble_application", return_value=_UnfinishedService(())
        ):
            code, stdout, stderr = _run(["list"])
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("检测到未完成的任务", stderr)


class MainFlowTest(unittest.TestCase):
    """验证 edit 的编辑器、重试和 stdin 错误。"""

    def _setup(self, root: str) -> tuple[Path, Path, Path]:
        """创建文件、状态和阻断规则。"""
        base = Path(root)
        files = base / "files"
        state = base / "state"
        files.mkdir()
        state.mkdir()
        (files / "A.txt").write_text("a", encoding="utf-8")
        rule = base / "rule.yaml"
        rule.write_text(
            """
name: blocked
parse:
  - template: "{title}"
render:
  - template: "{title}-{year}"
""",
            encoding="utf-8",
        )
        return files, state, rule

    def _plan(self, files: Path, state: Path, rule: Path) -> tuple[str, str]:
        """计划阻断任务并返回标识和源路径。"""
        with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
            code, stdout, _ = _run(
                ["plan", "--dir", str(files), "--rule", str(rule), "--json"]
            )
            self.assertEqual(code, 3)
            source = json.loads(stdout)["changes"][0]["source"]
            _, stdout, _ = _run(["list", "--dir", str(files), "--json"])
            batch_id = json.loads(stdout)[0]["id"]
        return batch_id, source

    def _sheet(self, source: str) -> str:
        """构造填好年份的决策表。"""
        return f'{json.dumps(source, ensure_ascii=False)}:\n  year: "2024"\n'

    def test_edit_uses_editor_and_applies(self) -> None:
        """未指定 --print/--stdin 时调用系统编辑器。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            batch_id, source = self._plan(files, state, rule)
            with (
                patch.dict(os.environ, {"SR_STATE_DIR": str(state)}),
                patch("sr.cli.main.edit_text", return_value=self._sheet(source)),
            ):
                code, _, stderr = _run(["edit", batch_id])
                self.assertEqual(code, 0)
                self.assertEqual(stderr, "")
                code, _, _ = _run(["apply", batch_id])
            self.assertEqual(code, 0)
            self.assertTrue((files / "A-2024.txt").exists())

    def test_editor_error_returns_one(self) -> None:
        """编辑器异常转换为应用错误。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            batch_id, _ = self._plan(files, state, rule)
            with (
                patch.dict(os.environ, {"SR_STATE_DIR": str(state)}),
                patch("sr.cli.main.edit_text", side_effect=EditorError("no editor")),
            ):
                code, stdout, stderr = _run(["edit", batch_id])
            self.assertEqual(code, 1)
            self.assertEqual(stdout, "")
            self.assertIn("no editor", stderr)

    def test_invalid_sheet_retries_then_succeeds(self) -> None:
        """第一次保存无效时提示并重试。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            batch_id, source = self._plan(files, state, rule)
            with (
                patch.dict(os.environ, {"SR_STATE_DIR": str(state)}),
                patch(
                    "sr.cli.main.edit_text",
                    side_effect=["- not a mapping\n", self._sheet(source)],
                ),
            ):
                code, stdout, stderr = _run(["edit", batch_id])
            self.assertEqual(code, 0)
            self.assertIn("决策表有错误", stderr)
            self.assertNotEqual(stdout, "")

    def test_invalid_stdin_encoding_returns_one(self) -> None:
        """标准输入不是 UTF-8 时返回 1。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            batch_id, _ = self._plan(files, state, rule)

            class _BadStdin:
                buffer = io.BytesIO(b"\xff")

            with (
                patch.dict(os.environ, {"SR_STATE_DIR": str(state)}),
                patch("sys.stdin", _BadStdin()),
            ):
                code, stdout, stderr = _run(["edit", batch_id, "--stdin"])
            self.assertEqual(code, 1)
            self.assertEqual(stdout, "")
            self.assertIn("UTF-8", stderr)

    def test_apply_without_candidates_returns_one(self) -> None:
        """没有可用任务时 apply 返回 1。"""
        with TemporaryDirectory() as root:
            files, state, _ = self._setup(root)
            with (
                patch.dict(os.environ, {"SR_STATE_DIR": str(state)}),
                patch("sr.cli.main.Path.cwd", return_value=files),
            ):
                code, stdout, stderr = _run(["apply"])
            self.assertEqual(code, 1)
            self.assertEqual(stdout, "")
            self.assertIn("没有可用任务", stderr)

    def test_redo_without_id_uses_redo_stack(self) -> None:
        """省略标识时 redo 选取可重做任务。"""
        with TemporaryDirectory() as root:
            files, state, _ = self._setup(root)
            good = Path(root) / "good.yaml"
            good.write_text(
                """
name: good
parse:
  - template: "{title}"
render:
  - template: "{title}-done"
""",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                _run(["plan", "--dir", str(files), "--rule", str(good), "--json"])
                _, stdout, _ = _run(["list", "--dir", str(files), "--json"])
                batch_id = json.loads(stdout)[0]["id"]
                _run(["apply", batch_id])
                _run(["undo", batch_id])
                with patch("sr.cli.main.Path.cwd", return_value=files):
                    code, _, stderr = _run(["redo"])
            self.assertEqual(code, 0)
            self.assertEqual(stderr, "")
            self.assertTrue((files / "A-done.txt").exists())

    def test_redo_without_candidates_returns_one(self) -> None:
        """没有可重做任务时 redo 返回 1。"""
        with TemporaryDirectory() as root:
            files, state, _ = self._setup(root)
            with (
                patch.dict(os.environ, {"SR_STATE_DIR": str(state)}),
                patch("sr.cli.main.Path.cwd", return_value=files),
            ):
                code, stdout, stderr = _run(["redo"])
            self.assertEqual(code, 1)
            self.assertEqual(stdout, "")
            self.assertIn("没有可重做的任务", stderr)

    def test_edit_retries_exhausted_returns_one(self) -> None:
        """编辑器连续三次保存无效时取消。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            batch_id, _ = self._plan(files, state, rule)
            with (
                patch.dict(os.environ, {"SR_STATE_DIR": str(state)}),
                patch(
                    "sr.cli.main.edit_text",
                    side_effect=["- invalid\n", "- invalid\n", "- invalid\n"],
                ),
            ):
                code, stdout, stderr = _run(["edit", batch_id])
            self.assertEqual(code, 1)
            self.assertEqual(stdout, "")
            self.assertIn("多次保存无效", stderr)


if __name__ == "__main__":
    unittest.main()
