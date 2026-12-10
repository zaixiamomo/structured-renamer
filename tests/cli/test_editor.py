"""系统编辑器的命令选择、临时文件和失败分支。"""

import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from sr.cli.editor import EditorError, edit_text


class EditorCommandTest(unittest.TestCase):
    """验证编辑器环境变量优先级和命令拆分。"""

    def test_environment_precedence(self) -> None:
        """SR_EDITOR 优先于 VISUAL 和 EDITOR。"""
        from sr.cli.editor import _editor_command

        with patch.dict(
            os.environ,
            {"SR_EDITOR": "sr-editor", "VISUAL": "visual", "EDITOR": "editor"},
            clear=True,
        ):
            self.assertEqual(_editor_command()[0], "sr-editor")
        with patch.dict(
            os.environ, {"VISUAL": "visual", "EDITOR": "editor"}, clear=True
        ):
            self.assertEqual(_editor_command()[0], "visual")
        with patch.dict(os.environ, {"EDITOR": "editor"}, clear=True):
            self.assertEqual(_editor_command()[0], "editor")

    def test_default_editor_by_platform(self) -> None:
        """没有环境变量时使用平台默认编辑器。"""
        from sr.cli.editor import _editor_command

        with patch.dict(os.environ, {}, clear=True):
            expected = "notepad" if os.name == "nt" else "vi"
            self.assertEqual(_editor_command()[0], expected)

    def test_quoted_command_is_split(self) -> None:
        """带引号的命令路径保持完整。"""
        from sr.cli.editor import _editor_command

        with patch.dict(
            os.environ,
            {"SR_EDITOR": '"C:\\Program Files\\Editor\\editor.exe" --wait'},
            clear=True,
        ):
            parts = _editor_command()
        self.assertEqual(parts[-1], "--wait")
        self.assertTrue(parts[0].endswith("editor.exe"))
        self.assertNotIn('"', parts[0])

    def test_empty_editor_falls_back(self) -> None:
        """空白 SR_EDITOR 视为未设置并使用平台默认值。"""
        from sr.cli.editor import _editor_command

        with patch.dict(
            os.environ,
            {"SR_EDITOR": "   ", "VISUAL": "visual"},
            clear=True,
        ):
            expected = "notepad" if os.name == "nt" else "vi"
            self.assertEqual(_editor_command()[0], expected)


class EditTextTest(unittest.TestCase):
    """验证临时文件写入、编辑和清理。"""

    def _run(self, behavior) -> str:
        """用模拟编辑器执行一次编辑。"""
        with patch("sr.cli.editor.subprocess.run", side_effect=behavior):
            return edit_text("original")

    def test_returns_edited_content_and_removes_temp(self) -> None:
        """编辑器返回后读取结果并删除临时文件。"""
        paths = []

        def behavior(command, check=False):
            path = Path(command[-1])
            paths.append(path)
            path.write_text("edited", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0)

        self.assertEqual(self._run(behavior), "edited")
        self.assertEqual(len(paths), 1)
        self.assertFalse(paths[0].exists())
        self.assertEqual(paths[0].suffix, ".yaml")

    def test_nonzero_exit_rejected(self) -> None:
        """编辑器非零退出视为未保存。"""

        def behavior(command, check=False):
            return subprocess.CompletedProcess(command, 1)

        with self.assertRaisesRegex(EditorError, "退出码 1"):
            self._run(behavior)

    def test_missing_editor_reported(self) -> None:
        """找不到编辑器时给出可行动错误。"""

        def behavior(command, check=False):
            raise FileNotFoundError(command[0])

        with self.assertRaisesRegex(EditorError, "找不到编辑器"):
            self._run(behavior)

    def test_unreadable_result_reported(self) -> None:
        """临时文件被删除时报告读取失败。"""

        def behavior(command, check=False):
            Path(command[-1]).unlink(missing_ok=True)
            return subprocess.CompletedProcess(command, 0)

        with self.assertRaisesRegex(EditorError, "无法读取编辑结果"):
            self._run(behavior)


if __name__ == "__main__":
    unittest.main()
