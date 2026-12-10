"""缺口在核心管线中的产生、分类与并行合并。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.adapters.legacy import YamlCodec
from sr.core.resolution.fact import Fact
from sr.core.runtime.errors import BlockedError, FileError, UnmatchedError
from sr.core.runtime.run import run_compiled
from tests.support.compilers import rule_compiler


def _compile(text: str):
    """解析并编译一份 YAML 规则。"""
    return rule_compiler().compile(YamlCodec().decode(text))


def _run(
    rule_text: str,
    stem: str,
    *,
    extra_rules: tuple[str, ...] = (),
    max_workers: int = 1,
):
    """在临时路径上运行一条规则，返回对应 FileState。"""
    compiled = _compile(rule_text)
    rules = (compiled, *(_compile(text) for text in extra_rules))
    with TemporaryDirectory() as root:
        path = Path(root) / f"{stem}.txt"
        return run_compiled((path,), rules, max_workers=max_workers)[path]


class GapTest(unittest.TestCase):
    """验证需要用户判断的未解决如何进入阻断。"""

    def test_branch_ambiguity_is_a_gap(self) -> None:
        """规则内同分分支产生一个规则缺口。"""
        state = _run(
            """
name: t
parse:
  - template: "{a} - {b}"
  - template: "{a} - {b}"
render:
  - template: "{a}"
""",
            "A - B",
        )
        self.assertIsInstance(state.error, BlockedError)
        (gap,) = state.gaps
        self.assertEqual(gap.field, "rule")
        self.assertEqual(gap.code, "ambiguous")
        self.assertIn("rule=t", gap.scope)
        self.assertIn("branches=1, 2", gap.scope)

    def test_cross_rule_ambiguity_keeps_rule_names(self) -> None:
        """跨规则并列的 scope 包含参与匹配的规则名。"""
        state = _run(
            """
name: one
parse:
  - template: "{a} - {b}"
render:
  - template: "{a}"
""",
            "A - B",
            extra_rules=(
                """
name: two
parse:
  - template: "{a} - {b}"
render:
  - template: "{a}"
""",
            ),
        )
        self.assertIsInstance(state.error, BlockedError)
        (gap,) = state.gaps
        self.assertEqual(gap.field, "rule")
        self.assertIn("rules=one,two", gap.scope)

    def test_required_source_missing_is_a_gap(self) -> None:
        """必要来源缺失产生字段级缺口。"""
        state = _run(
            """
name: t
parse:
  - template: "{title}"
render:
  - template: "{title}"
fields:
  title:
    allowed: [filename, media]
    required: [media]
""",
            "A",
        )
        self.assertIsInstance(state.error, BlockedError)
        (gap,) = state.gaps
        self.assertEqual(gap.field, "title")
        self.assertEqual(gap.code, "missing")
        self.assertEqual(gap.scope, "policy|field=title|code=missing")

    def test_same_file_keeps_multiple_gaps(self) -> None:
        """同一文件可同时保留多个字段缺口。"""
        state = _run(
            """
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
""",
            "Show - 01 - 1080",
        )
        self.assertIsInstance(state.error, BlockedError)
        self.assertEqual(
            [(gap.field, gap.code) for gap in state.gaps],
            [("title", "missing"), ("height", "missing")],
        )

    def test_missing_render_field_is_a_field_gap(self) -> None:
        """渲染字段没有任何来源时按字段产生缺口。"""
        state = _run(
            """
name: t
parse:
  - template: "{title}"
render:
  - template: "{title}-{year}"
""",
            "A",
        )
        self.assertIsInstance(state.error, BlockedError)
        (gap,) = state.gaps
        self.assertEqual(gap.field, "year")
        self.assertEqual(gap.code, "missing")
        self.assertEqual(gap.scope, "selecting|field=year|code=missing")

    def test_manual_fact_makes_render_field_producible(self) -> None:
        """持久事实可以直接补齐没有捕获和生产者的字段。"""
        compiled = _compile(
            """
name: t
parse:
  - template: "{title}"
render:
  - template: "{title}-{year}"
"""
        )
        with TemporaryDirectory() as root:
            path = Path(root) / "A.txt"
            state = run_compiled(
                (path,),
                (compiled,),
                facts=(
                    Fact(
                        subject=str(path),
                        field="year",
                        value="2024",
                        source="human",
                    ),
                ),
            )[path]
        self.assertIsNone(state.error)
        self.assertEqual(state.result, "A-2024")

    def test_unmatched_is_not_a_gap(self) -> None:
        """未匹配规则仍按跳过处理，不产生缺口。"""
        state = _run(
            """
name: t
parse:
  - template: "{a}.{b}"
render:
  - template: "{a}"
""",
            "A - B",
        )
        self.assertIsInstance(state.error, UnmatchedError)
        self.assertEqual(state.gaps, ())

    def test_condition_missing_field_is_not_a_gap(self) -> None:
        """条件引用不可生产字段仍是普通失败。"""
        state = _run(
            """
name: t
parse:
  - template: "{title}"
render:
  - template: "{title}"
    condition: "missing == 'x'"
  - template: "{title}"
""",
            "A",
        )
        self.assertIsInstance(state.error, FileError)
        self.assertNotIsInstance(state.error, BlockedError)
        self.assertEqual(state.gaps, ())

    def test_parallel_groups_keep_each_file_gaps(self) -> None:
        """并行分组不会丢失各文件的缺口。"""
        rule = """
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
        compiled = _compile(rule)
        with TemporaryDirectory() as root:
            paths = tuple(
                Path(root) / name for name in ("A - 01 - 1.txt", "B - 02 - 2.txt")
            )
            states = run_compiled(paths, (compiled,), max_workers=2)
        for path in paths:
            state = states[path]
            self.assertIsInstance(state.error, BlockedError)
            self.assertEqual(len(state.gaps), 2)


if __name__ == "__main__":
    unittest.main()
