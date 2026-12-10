"""CLI 退出码、JSON 输出和文件副作用。来源：README.md#命令。"""

import contextlib
import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from sr.cli.main import main
from tests.support.harness import snapshot_tree


def _run(argv: list[str]) -> tuple[int, str, str]:
    """执行一次 CLI 并返回退出码、标准输出和标准错误。"""
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class CliCommandTest(unittest.TestCase):
    """验证 CLI 成功、阻断和错误路径。"""

    def _setup(self, root: str) -> tuple[Path, Path, Path]:
        """创建文件目录、状态目录和规则文件。"""
        base = Path(root)
        files = base / "files"
        state = base / "state"
        files.mkdir()
        state.mkdir()
        (files / "Alpha - 1 - Sample A.txt").write_text("a", encoding="utf-8")
        rule = base / "rule.yaml"
        rule.write_text(
            """
name: cli
parse:
  - template: "{category} - {index=digits} - {title}"
render:
  - template: "{index:zpad(3)}_{category}_{title:replace(' ', '_')}"
""",
            encoding="utf-8",
        )
        return files, state, rule

    def test_plan_apply_undo_through_cli(self) -> None:
        """plan、apply、undo 的退出码和文件状态符合文档。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            before = snapshot_tree(files)
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                code, stdout, stderr = _run(
                    ["plan", "--dir", str(files), "--rule", str(rule), "--json"]
                )
                self.assertEqual(code, 0)
                self.assertEqual(stderr, "")
                document = json.loads(stdout)
                self.assertEqual(
                    document["changes"][0]["target"],
                    str(files / "001_Alpha_Sample_A.txt"),
                )
                self.assertEqual(snapshot_tree(files), before)

                code, stdout, _ = _run(["list", "--dir", str(files), "--json"])
                self.assertEqual(code, 0)
                batch_id = json.loads(stdout)[0]["id"]

                code, _, stderr = _run(["apply", batch_id])
                self.assertEqual(code, 0)
                self.assertEqual(stderr, "")
                self.assertTrue((files / "001_Alpha_Sample_A.txt").exists())

                code, _, stderr = _run(["undo", batch_id])
                self.assertEqual(code, 0)
                self.assertEqual(stderr, "")
                self.assertEqual(snapshot_tree(files), before)

    def test_plan_accepts_json_rule_file(self) -> None:
        """plan 可以直接读取 JSON 规则文件。"""
        with TemporaryDirectory() as root:
            files, state, _ = self._setup(root)
            rule = Path(root) / "rule.json"
            rule.write_text(
                json.dumps(
                    {
                        "name": "cli-json",
                        "parse": [
                            {"template": "{category} - {index=digits} - {title}"}
                        ],
                        "render": [
                            {
                                "template": (
                                    "{index:zpad(3)}_{category}"
                                    "_{title:replace(' ', '_')}"
                                )
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                code, stdout, stderr = _run(
                    ["plan", "--dir", str(files), "--rule", str(rule), "--json"]
                )
            self.assertEqual(code, 0)
            self.assertEqual(stderr, "")
            document = json.loads(stdout)
            self.assertEqual(
                document["changes"][0]["target"],
                str(files / "001_Alpha_Sample_A.txt"),
            )

    def test_blocked_plan_returns_exit_code_three(self) -> None:
        """仍有待决策项时 plan 返回 3，但 JSON 保持可解析。"""
        with TemporaryDirectory() as root:
            files, state, _ = self._setup(root)
            rule = Path(root) / "blocked.yaml"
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
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                code, stdout, stderr = _run(
                    ["plan", "--dir", str(files), "--rule", str(rule), "--json"]
                )
            self.assertEqual(code, 3)
            self.assertEqual(stderr, "")
            document = json.loads(stdout)
            self.assertEqual(document["changes"][0]["gaps"][0]["code"], "missing")

    def test_missing_directory_returns_one(self) -> None:
        """目录不存在时返回 1，错误写到标准错误。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                code, stdout, stderr = _run(
                    [
                        "plan",
                        "--dir",
                        str(files / "missing"),
                        "--rule",
                        str(rule),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertEqual(stdout, "")
            self.assertNotEqual(stderr, "")

    def test_missing_required_argument_exits_two(self) -> None:
        """缺少必填参数时 argparse 返回 2。"""
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as ctx:
            main(["plan"])
        self.assertEqual(ctx.exception.code, 2)

    def test_no_color_removes_ansi(self) -> None:
        """--no-color 不输出 ANSI 转义。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                code, stdout, _ = _run(
                    [
                        "plan",
                        "--dir",
                        str(files),
                        "--rule",
                        str(rule),
                        "--no-color",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertNotIn("\x1b", stdout)
            self.assertIn("001_Alpha_Sample_A.txt", stdout)

    def _blocked_rule(self, root: str) -> Path:
        """写入一条需要人工补年份的规则。"""
        rule = Path(root) / "blocked.yaml"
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
        return rule

    def _plan_blocked(self, files: Path, state: Path, rule: Path) -> tuple[str, str]:
        """计划阻断任务并返回任务标识和源路径。"""
        with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
            code, stdout, _ = _run(
                ["plan", "--dir", str(files), "--rule", str(rule), "--json"]
            )
            self.assertEqual(code, 3)
            source = json.loads(stdout)["changes"][0]["source"]
            code, stdout, _ = _run(["list", "--dir", str(files), "--json"])
            self.assertEqual(code, 0)
            batch_id = json.loads(stdout)[0]["id"]
        return batch_id, source

    def test_edit_print_shows_decision_sheet(self) -> None:
        """edit --print 输出待决策字段。"""
        with TemporaryDirectory() as root:
            files, state, _ = self._setup(root)
            batch_id, source = self._plan_blocked(
                files, state, self._blocked_rule(root)
            )
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                code, stdout, stderr = _run(["edit", batch_id, "--print"])
            self.assertEqual(code, 0)
            self.assertEqual(stderr, "")
            self.assertIn(json.dumps(source, ensure_ascii=False), stdout)
            self.assertIn('year: ""', stdout)

    def test_edit_stdin_updates_plan(self) -> None:
        """edit --stdin 导入决策后可以执行。"""
        with TemporaryDirectory() as root:
            files, state, _ = self._setup(root)
            batch_id, source = self._plan_blocked(
                files, state, self._blocked_rule(root)
            )
            sheet = f'{json.dumps(source, ensure_ascii=False)}:\n  year: "2024"\n'
            with (
                patch.dict(os.environ, {"SR_STATE_DIR": str(state)}),
                patch("sys.stdin", io.StringIO(sheet)),
            ):
                code, _, stderr = _run(["edit", batch_id, "--stdin"])
                self.assertEqual(code, 0)
                self.assertEqual(stderr, "")
                code, _, stderr = _run(["apply", batch_id])
            self.assertEqual(code, 0)
            self.assertEqual(stderr, "")
            self.assertTrue((files / "Alpha - 1 - Sample A-2024.txt").exists())

    def test_edit_stdin_json(self) -> None:
        """edit --stdin --json 输出可解析的任务文档。"""
        with TemporaryDirectory() as root:
            files, state, _ = self._setup(root)
            batch_id, source = self._plan_blocked(
                files, state, self._blocked_rule(root)
            )
            sheet = f'{json.dumps(source, ensure_ascii=False)}:\n  year: "2024"\n'
            with (
                patch.dict(os.environ, {"SR_STATE_DIR": str(state)}),
                patch("sys.stdin", io.StringIO(sheet)),
            ):
                code, stdout, stderr = _run(["edit", batch_id, "--stdin", "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(stderr, "")
            document = json.loads(stdout)
            self.assertEqual(
                document["changes"][0]["target"],
                str(files / "Alpha - 1 - Sample A-2024.txt"),
            )

    def test_show_json_and_check(self) -> None:
        """show --json 输出文档，show --check 按阻断返回 3。"""
        with TemporaryDirectory() as root:
            files, state, _ = self._setup(root)
            batch_id, _ = self._plan_blocked(files, state, self._blocked_rule(root))
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                code, stdout, stderr = _run(["show", batch_id, "--json"])
                self.assertEqual(code, 0)
                self.assertEqual(stderr, "")
                self.assertEqual(
                    json.loads(stdout)["changes"][0]["gaps"][0]["code"],
                    "missing",
                )
                code, _, _ = _run(["show", batch_id, "--check"])
            self.assertEqual(code, 3)

    def test_show_ready_check_exit_zero(self) -> None:
        """可执行任务的 show --check 返回 0。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                _run(["plan", "--dir", str(files), "--rule", str(rule), "--json"])
                _, stdout, _ = _run(["list", "--dir", str(files), "--json"])
                batch_id = json.loads(stdout)[0]["id"]
                code, _, _ = _run(["show", batch_id, "--check"])
            self.assertEqual(code, 0)

    def test_list_empty_json_and_text(self) -> None:
        """没有任务时 JSON 为空列表，文本为提示。"""
        with TemporaryDirectory() as root:
            files, state, _ = self._setup(root)
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                code, stdout, _ = _run(["list", "--dir", str(files), "--json"])
                self.assertEqual(code, 0)
                self.assertEqual(json.loads(stdout), [])
                code, stdout, _ = _run(["list", "--dir", str(files)])
            self.assertEqual(code, 0)
            self.assertIn("没有任务记录", stdout)

    def test_discard_removes_task(self) -> None:
        """discard 删除计划任务。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                _run(["plan", "--dir", str(files), "--rule", str(rule), "--json"])
                _, stdout, _ = _run(["list", "--dir", str(files), "--json"])
                batch_id = json.loads(stdout)[0]["id"]
                code, stdout, stderr = _run(["discard", batch_id])
                self.assertEqual(code, 0)
                self.assertEqual(stderr, "")
                self.assertIn("已丢弃任务", stdout)
                _, stdout, _ = _run(["list", "--dir", str(files), "--json"])
            self.assertEqual(json.loads(stdout), [])

    def test_redo_after_undo(self) -> None:
        """redo 把已撤销任务重新执行。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                _run(["plan", "--dir", str(files), "--rule", str(rule), "--json"])
                _, stdout, _ = _run(["list", "--dir", str(files), "--json"])
                batch_id = json.loads(stdout)[0]["id"]
                _run(["apply", batch_id])
                _run(["undo", batch_id])
                code, _, stderr = _run(["redo", batch_id])
            self.assertEqual(code, 0)
            self.assertEqual(stderr, "")
            self.assertTrue((files / "001_Alpha_Sample_A.txt").exists())

    def test_apply_json(self) -> None:
        """apply --json 输出执行后的任务。"""
        with TemporaryDirectory() as root:
            files, state, rule = self._setup(root)
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                _run(["plan", "--dir", str(files), "--rule", str(rule), "--json"])
                _, stdout, _ = _run(["list", "--dir", str(files), "--json"])
                batch_id = json.loads(stdout)[0]["id"]
                code, stdout, stderr = _run(["apply", batch_id, "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(stderr, "")
            document = json.loads(stdout)
            self.assertTrue(document["changes"][0]["applied"])

    def test_missing_task_returns_one(self) -> None:
        """不存在的任务返回 1 并写标准错误。"""
        with TemporaryDirectory() as root:
            _, state, _ = self._setup(root)
            with patch.dict(os.environ, {"SR_STATE_DIR": str(state)}):
                code, stdout, stderr = _run(["show", "missing"])
            self.assertEqual(code, 1)
            self.assertEqual(stdout, "")
            self.assertIn("任务不存在", stderr)

    def test_keyboard_interrupt_returns_130(self) -> None:
        """用户中断返回 130。"""
        with patch(
            "sr.bootstrap.assemble_application",
            side_effect=KeyboardInterrupt,
        ):
            code, stdout, stderr = _run(["list"])
        self.assertEqual(code, 130)
        self.assertEqual(stdout, "")
        self.assertIn("已中断", stderr)


if __name__ == "__main__":
    unittest.main()
