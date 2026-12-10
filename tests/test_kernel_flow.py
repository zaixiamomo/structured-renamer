import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

from sr.adapters.kernel import KernelCodec
from sr.adapters.state_codec import StateCodec
from sr.application.errors import ApplicationError
from sr.bootstrap import (
    assemble_application,
    assemble_kernel_application,
    assemble_legacy_application,
    build_service,
)
from sr.configuration import Configuration


class KernelFlowTest(unittest.TestCase):
    """验证新内核计划能复用文件事务，并在重启后恢复。"""

    def setUp(self) -> None:
        """创建独立文件、规则和状态目录。"""
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.files = self.root / "files"
        self.files.mkdir()
        self.state = self.root / "state"
        self.rule = self.root / "rule.yaml"
        self.document = {
            "name": "kernel-flow",
            "parse": [{"template": "{title} - {index}"}],
            "render": [{"template": "{index:zpad(3)}_{title}"}],
        }
        self.rule.write_text(json.dumps(self.document), encoding="utf-8")
        self.source = self.files / "Alpha - 1.txt"
        self.source.write_bytes(b"original contents")
        self.target = self.files / "001_Alpha.txt"
        self.configuration = Configuration(state_dir=self.state)

    def _cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        """在新进程中运行 CLI，隔离全局历史。"""
        return subprocess.run(
            [sys.executable, "-m", "sr.cli", *args],
            env={**os.environ, "SR_STATE_DIR": str(self.state), "PYTHONUTF8": "1"},
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )

    def test_cli_plan_apply_undo_across_processes(self) -> None:
        """预览不移动文件，执行和撤销跨进程保留内容。"""
        result = self._cli(
            "plan",
            "--kernel",
            "--dir",
            str(self.files),
            "--rule",
            str(self.rule),
            "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        planned = json.loads(result.stdout)
        self.assertEqual(planned["changes"][0]["target"], str(self.target))
        self.assertTrue(self.source.exists())
        self.assertFalse(self.target.exists())
        batch_id = planned["id"]
        # 规则文件不再参与执行和撤销；使用已保存的计划与身份快照。
        self.rule.unlink()
        applied = self._cli("apply", batch_id, "--json")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(json.loads(applied.stdout)["status"], "applied")
        self.assertEqual(self.target.read_bytes(), b"original contents")
        self.assertFalse(self.source.exists())
        undone = self._cli("undo", batch_id)
        self.assertEqual(undone.returncode, 0, undone.stderr)
        self.assertEqual(self.source.read_bytes(), b"original contents")
        self.assertFalse(self.target.exists())
        self.assertEqual(
            sorted(p.name for p in self.files.iterdir()), [self.source.name]
        )

    def test_yaml_plan_does_not_run_old_kernel(self) -> None:
        """新 YAML 入口复用旧插件目录，但不运行旧 core 管线。"""
        rule = KernelCodec().decode(self.rule.read_text(encoding="utf-8"))
        self.rule.write_text(KernelCodec().encode(rule), encoding="utf-8")
        with patch(
            "sr.adapters.legacy.engine.run_compiled",
            side_effect=AssertionError,
        ):
            service = assemble_kernel_application(self.configuration)
            batch = service.plan(self.files, self.rule)
        self.assertEqual(batch.rule_engine, "kernel")
        self.assertEqual(batch.changes[0].target, self.target)
        # 普通入口重载后也必须拒绝把新规则交给旧内核编辑。
        restored = assemble_legacy_application(self.configuration)
        with self.assertRaisesRegex(ApplicationError, "暂不支持 edit"):
            restored.edit(batch.id, ())
        self.assertEqual(restored.find_batch(batch.id).rule_engine, "kernel")

    def test_conflicting_target_is_not_overwritten(self) -> None:
        """现有预检阻止重复目标，apply 不覆盖文件。"""
        self.document["render"] = [{"template": "same"}]
        self.rule.write_text(json.dumps(self.document), encoding="utf-8")
        other = self.files / "Beta - 2.txt"
        other.write_bytes(b"other contents")
        service = assemble_kernel_application(self.configuration)
        batch = service.plan(self.files, self.rule)
        self.assertTrue(all(change.failed for change in batch.changes))
        service.apply(batch.id)
        self.assertEqual(self.source.read_bytes(), b"original contents")
        self.assertEqual(other.read_bytes(), b"other contents")
        self.assertFalse((self.files / "same.txt").exists())

    def test_default_engine_is_kernel_with_legacy_fallback(self) -> None:
        """默认入口使用新内核，显式入口仍可回退旧内核。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            files = base / "files"
            files.mkdir()
            source = files / "Alpha - 1.txt"
            source.write_text("x", encoding="utf-8")
            rule = base / "rule.yaml"
            rule.write_text(
                """
name: default-engine
parse:
  - template: "{title} - {index}"
render:
  - template: "{index:zpad(3)}_{title}"
""",
                encoding="utf-8",
            )
            configuration = Configuration(state_dir=base / "state")
            kernel_batch = assemble_application(configuration).plan(files, rule)
            self.assertEqual(kernel_batch.rule_engine, "kernel")
            legacy_batch = assemble_legacy_application(configuration).plan(files, rule)
            self.assertEqual(legacy_batch.rule_engine, "legacy")

    def test_build_service_selects_engine_from_configuration(self) -> None:
        """引擎选择由配置决定，未知内核启动即失败。"""
        with TemporaryDirectory() as root:
            state = Path(root) / "state"
            self.assertEqual(
                build_service(Configuration(state_dir=state)).engine_name,
                "kernel",
            )
            self.assertEqual(
                build_service(
                    Configuration(state_dir=state, engine="legacy")
                ).engine_name,
                "legacy",
            )
            with self.assertRaises(ValueError):
                Configuration(state_dir=state, engine="unknown")

    def test_changed_source_is_not_moved(self) -> None:
        """计划后被修改的文件不能按旧快照执行。"""
        service = assemble_kernel_application(self.configuration)
        batch = service.plan(self.files, self.rule)
        self.source.write_bytes(b"modified after planning")
        result = service.apply(batch.id)
        self.assertTrue(result.changes[0].failed)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.source.read_bytes(), b"modified after planning")

    def test_unmatched_or_blocked_is_saved_as_task(self) -> None:
        """未匹配和规则歧义与旧内核一样保存为任务，不中止整批。"""
        for template, status in (("literal", "unmatched"), ("{title}", "blocked")):
            with self.subTest(status=status):
                document = {
                    "name": "unsupported-result",
                    "parse": [{"template": template}],
                    "render": [{"template": "new-name"}]
                    if status == "unmatched"
                    else [{"template": "{title}"}, {"template": "{title}_other"}],
                }
                self.rule.write_text(json.dumps(document), encoding="utf-8")
                service = assemble_kernel_application(self.configuration)
                batch = service.plan(self.files, self.rule)
                change = batch.changes[0]
                if status == "unmatched":
                    self.assertTrue(change.unmatched)
                else:
                    self.assertTrue(change.blocked)
                self.assertTrue(service.history())
                self.assertTrue(self.source.exists())

    def test_unknown_keys_and_duplicate_keys_are_rejected(self) -> None:
        """拒绝未知段落和重复键，防止规则被静默改写。"""
        with self.assertRaisesRegex(ValueError, "未知字段"):
            KernelCodec().decode(json.dumps({**self.document, "unknown": True}))
        with self.assertRaises(yaml.YAMLError):
            KernelCodec().decode("name: a\nname: b\nparse: []\nrender: []")

    def test_state_version_and_engine_validation(self) -> None:
        """新状态保留内核标记，缺失或未知标记不能回退到旧内核。"""
        service = assemble_kernel_application(self.configuration)
        service.plan(self.files, self.rule)
        state_file = self.state / "state.json"
        document = json.loads(state_file.read_text(encoding="utf-8"))
        self.assertEqual(document["version"], 3)
        batch = document["ledger"]["batches"][0]
        batch.pop("rule_engine")
        with self.assertRaises(TypeError):
            StateCodec().decode(json.dumps(document))
        batch["rule_engine"] = "unknown"
        with self.assertRaisesRegex(ValueError, "未知规则内核"):
            StateCodec().decode(json.dumps(document))
