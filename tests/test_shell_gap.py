"""缺口在应用壳中的统计、持久化与恢复。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.adapters.filesystem import LocalFileSystem
from sr.adapters.legacy import YamlCodec
from sr.adapters.state_codec import StateCodec
from sr.adapters.state_store import LocalStateStore
from sr.application.answer import Answer
from sr.cli.report import format_batch
from tests.support.delimiters import TEST_DELIMITERS
from tests.support.fakes import legacy_service


class _EmptyExtenders:
    """为测试提供空的拓展能力。"""

    @property
    def extenders(self):
        return {}

    def create_batch(self, required):
        return {}


_RULE = """
name: t
parse:
  - template: "{title} - {index=digits} - {height}"
render:
  - template: "{title}-{index}-{height}"
fields:
  title:
    allowed: [filename, media]
    required: [media]
  height:
    allowed: [filename, media]
    required: [media]
"""


class ShellGapTest(unittest.TestCase):
    """验证阻断进入现有批次、统计和状态文件。"""

    def test_missing_render_field_can_be_resolved_by_decision(self) -> None:
        """渲染字段缺失时阻断，补人工决策后重新计划可以改名。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            files = base / "files"
            state_dir = base / "state"
            files.mkdir()
            state_dir.mkdir()
            episode = files / "A.txt"
            episode.write_text("x", encoding="utf-8")
            rule = base / "rule.yaml"
            rule.write_text(
                """
name: t
parse:
  - template: "{title}"
render:
  - template: "{title}-{year}"
""",
                encoding="utf-8",
            )

            service = legacy_service(
                LocalFileSystem(),
                YamlCodec(),
                LocalStateStore(state_dir, StateCodec()),
                extenders=_EmptyExtenders(),
                delimiters=TEST_DELIMITERS,
            )
            blocked = service.plan(files, rule)
            change = blocked.changes[0]
            self.assertEqual(
                [(gap.field, gap.code) for gap in change.gaps],
                [("year", "missing")],
            )

            ready = service.edit(
                blocked.short_id,
                (
                    Answer(
                        subject=str(change.source),
                        field="year",
                        value="2024",
                    ),
                ),
            )
            change = ready.changes[0]
            self.assertFalse(change.blocked)
            self.assertEqual(change.target.name, "A-2024.txt")

    def test_mixed_batch_keeps_blocked_gaps_after_reload(self) -> None:
        """成功文件正常改名，阻断文件保留多缺口并可重新加载。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            files = base / "files"
            state_dir = base / "state"
            files.mkdir()
            state_dir.mkdir()
            good = files / "Good - 01 - 1080.txt"
            bad = files / "Bad - 02 - 720.txt"
            good.write_text("good", encoding="utf-8")
            bad.write_text("bad", encoding="utf-8")
            rule = base / "rule.yaml"
            rule.write_text(_RULE, encoding="utf-8")

            store = LocalStateStore(state_dir, StateCodec())
            service = legacy_service(
                LocalFileSystem(),
                YamlCodec(),
                store,
                extenders=_EmptyExtenders(),
                delimiters=TEST_DELIMITERS,
            )
            planned = service.plan(files, rule)
            good_subject = next(
                str(change.source)
                for change in planned.changes
                if change.source.name == good.name
            )
            edited = service.edit(
                planned.short_id,
                (
                    Answer(subject=good_subject, field="title", value="Good"),
                    Answer(subject=good_subject, field="height", value="1080"),
                ),
            )
            batch = service.apply(edited.short_id)
            counts = batch.counts()
            self.assertEqual(counts.applied, 1)
            self.assertEqual(counts.blocked, 1)
            self.assertEqual(counts.failed, 0)

            by_name = {change.source.name: change for change in batch.changes}
            self.assertTrue(by_name[good.name].applied)
            self.assertEqual(
                [(gap.field, gap.code) for gap in by_name[bad.name].gaps],
                [("title", "missing"), ("height", "missing")],
            )

            text = format_batch(batch, color=False)
            self.assertIn("title：缺少必要来源：media", text)
            self.assertIn("height：缺少必要来源：media", text)
            self.assertIn("sr edit", text)

            loaded = store.load()
            saved = loaded.batches[0].changes
            blocked = next(change for change in saved if change.source.name == bad.name)
            self.assertEqual(
                [(gap.field, gap.code) for gap in blocked.gaps],
                [("title", "missing"), ("height", "missing")],
            )
            self.assertEqual(
                [(gap.field, gap.code) for gap in loaded.batches[0].gaps],
                [("title", "missing"), ("height", "missing")],
            )


if __name__ == "__main__":
    unittest.main()
