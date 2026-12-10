"""新内核字段策略与人工决策的端到端接缝。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.application.answer import Answer
from sr.bootstrap import assemble_kernel_application
from sr.configuration import Configuration


class KernelFieldsTest(unittest.TestCase):
    """验证缺字段阻断后可以补人工事实并执行。"""

    def test_human_fact_unblocks_and_applies(self) -> None:
        """新内核任务补人工决策后可以重新计划并改名。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            files = base / "files"
            files.mkdir()
            state = base / "state"
            source = files / "A.txt"
            source.write_text("x", encoding="utf-8")
            rule = base / "rule.yaml"
            rule.write_text(
                """
name: fields
parse:
  - template: "{title}"
render:
  - template: "{title}-{year}"
fields:
  year:
    allowed: [human]
    required: [human]
""",
                encoding="utf-8",
            )
            service = assemble_kernel_application(Configuration(state_dir=state))
            planned = service.plan(files, rule)
            change = planned.changes[0]
            self.assertTrue(change.blocked)
            self.assertEqual(
                [(gap.field, gap.code) for gap in change.gaps],
                [("year", "missing")],
            )

            edited = service.edit(
                planned.short_id,
                (Answer(subject=str(source), field="year", value="2024"),),
            )
            self.assertFalse(edited.changes[0].blocked)
            self.assertEqual(edited.changes[0].target.name, "A-2024.txt")

            applied = service.apply(edited.id)
            self.assertEqual(applied.counts().applied, 1)
            self.assertTrue((files / "A-2024.txt").exists())
            self.assertFalse(source.exists())


if __name__ == "__main__":
    unittest.main()
