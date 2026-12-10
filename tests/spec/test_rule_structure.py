"""规则结构、字段策略和分支选择。来源：docs/rule-reference.md#规则结构。"""

import unittest

from pydantic import ValidationError

from sr.core.compilation.policy import FieldPolicy
from sr.core.compilation.rule import Rule
from tests.support.assertions import assert_blocked, assert_renamed
from tests.support.compilers import rule_compiler
from tests.support.harness import run_rule


class RuleStructureTest(unittest.TestCase):
    """验证完整规则的编译、默认加工和分支选择。"""

    def test_documented_example_produces_expected_name(self) -> None:
        """规则参考中的完整示例得到文档结果。"""
        rule = """
name: organize_samples
parse:
  - template: "{category:lower} - {index=digits} - {title}"
render:
  - template: '{index:zpad(3)}_{category}_{title:trim|replace(" ", "_")}'
"""
        state = run_rule(rule, "Alpha - 1 - Sample A")
        assert_renamed(state, "001_alpha_Sample_A")

    def test_unknown_top_level_key_rejected(self) -> None:
        """规则拒绝额外顶层字段。"""
        with self.assertRaises(ValidationError):
            Rule.model_validate(
                {
                    "name": "t",
                    "parse": [{"text": "{title}"}],
                    "render": [{"text": "{title}"}],
                    "unknown": True,
                }
            )

    def test_parse_and_render_are_required(self) -> None:
        """parse 和 render 必填。"""
        with self.assertRaises(ValidationError):
            Rule.model_validate({"name": "t"})

    def test_top_level_parse_transform_is_inherited(self) -> None:
        """分支未声明 transform 时继承顶层默认链。"""
        rule = """
name: t
transform:
  parse: lower
  render: 'replace(" ", "_")'
parse:
  - template: "{title}"
render:
  - template: "{title}"
"""
        state = run_rule(rule, "Hello World")
        assert_renamed(state, "hello_world")

    def test_empty_branch_transform_disables_default(self) -> None:
        """显式空串关闭继承的默认链。"""
        rule = """
name: t
transform:
  parse: lower
  render: lower
parse:
  - template: "{title}"
    transform: ""
render:
  - template: "{title}"
    transform: ""
"""
        state = run_rule(rule, "Hello")
        assert_renamed(state, "Hello")

    def test_explicit_branch_transform_replaces_default(self) -> None:
        """分支自己的加工链完整替换默认链，不追加。"""
        rule = """
name: t
transform:
  parse: lower
parse:
  - template: "{title}"
    transform: upper
render:
  - template: "{title}"
"""
        state = run_rule(rule, "Hello")
        assert_renamed(state, "HELLO")

    def test_parse_branch_condition_filters_match(self) -> None:
        """解析条件为假的分支不参与选择。"""
        rule = """
name: t
parse:
  - template: "{title}"
    condition: 'title == "A"'
  - template: "{title}"
render:
  - template: "{title}"
"""
        state = run_rule(rule, "B")
        assert_renamed(state, "B")

    def test_more_specific_parse_branch_wins(self) -> None:
        """固定文字更多的解析分支优先。"""
        rule = """
name: t
parse:
  - template: "{category} - {index=digits} - {title}"
  - template: "{category} - {index=digits} - {title} [{tag}]"
render:
  - template: "{title}-{tag}"
"""
        state = run_rule(rule, "Alpha - 1 - Sample A [A]")
        self.assertIsNone(state.error)
        assert state.captures is not None
        self.assertEqual(state.captures["title"].value, "Sample A")
        self.assertEqual(state.captures["tag"].value, "A")

    def test_equal_parse_branches_block(self) -> None:
        """同等具体度的解析分支产生歧义阻断。"""
        rule = """
name: t
parse:
  - template: "{a} - {b}"
  - template: "{a} - {b}"
render:
  - template: "{a}"
"""
        state = run_rule(rule, "A - B")
        assert_blocked(state, (("rule", "ambiguous"),))

    def test_single_true_render_condition_wins(self) -> None:
        """恰好一个条件为真时使用该输出分支。"""
        rule = """
name: t
parse:
  - template: "{title} [{tag}]"
render:
  - template: "{title}.marked"
    condition: 'tag == "A"'
  - template: "{title}"
"""
        state = run_rule(rule, "Show [A]")
        assert_renamed(state, "Show.marked")

    def test_render_fallback_used_when_no_condition_true(self) -> None:
        """没有条件命中时使用唯一无条件分支。"""
        rule = """
name: t
parse:
  - template: "{title} [{tag}]"
render:
  - template: "{title}.marked"
    condition: 'tag == "A"'
  - template: "{title}"
"""
        state = run_rule(rule, "Show [B]")
        assert_renamed(state, "Show")

    def test_multiple_true_render_conditions_block(self) -> None:
        """多个条件分支同时为真产生歧义阻断。"""
        rule = """
name: t
parse:
  - template: "{title}"
render:
  - template: "{title}.one"
    condition: 'title == "A"'
  - template: "{title}.two"
    condition: 'title == "A"'
"""
        state = run_rule(rule, "A")
        assert_blocked(state, (("render", "ambiguous"),))

    def test_multiple_render_fallbacks_block(self) -> None:
        """多个无条件分支产生歧义阻断。"""
        rule = """
name: t
parse:
  - template: "{title}"
render:
  - template: "{title}.one"
  - template: "{title}.two"
"""
        state = run_rule(rule, "A")
        assert_blocked(state, (("render", "ambiguous"),))

    def test_no_render_fallback_blocks(self) -> None:
        """没有条件命中且没有兜底分支时阻断。"""
        rule = """
name: t
parse:
  - template: "{title}"
render:
  - template: "{title}.one"
    condition: 'title == "B"'
"""
        state = run_rule(rule, "A")
        assert_blocked(state, (("render", "insufficient"),))


class FieldPolicyTest(unittest.TestCase):
    """验证字段来源策略的声明约束。"""

    def test_allowed_and_required_subset(self) -> None:
        """required 必须是 allowed 的子集。"""
        with self.assertRaisesRegex(ValueError, "required 必须是 allowed 的子集"):
            FieldPolicy(allowed=("filename",), required=("media",))

    def test_empty_source_rejected(self) -> None:
        """来源名不能为空。"""
        with self.assertRaisesRegex(ValueError, "来源名不能为空"):
            FieldPolicy(allowed=("",))

    def test_unknown_policy_rejected(self) -> None:
        """目前只支持 consensus。"""
        with self.assertRaises(ValidationError):
            FieldPolicy(policy="other")

    def test_extra_key_rejected(self) -> None:
        """字段策略拒绝额外键。"""
        with self.assertRaises(ValidationError):
            FieldPolicy.model_validate({"allowed": ["filename"], "unknown": True})

    def test_field_name_must_be_identifier(self) -> None:
        """字段策略的名称必须是合法标识符。"""
        with self.assertRaisesRegex(ValueError, "字段名必须是合法标识符"):
            Rule.model_validate(
                {
                    "name": "t",
                    "parse": [{"text": "{title}"}],
                    "render": [{"text": "{title}"}],
                    "fields": {"a-b": {"allowed": ["filename"]}},
                }
            )

    def test_fields_are_optional(self) -> None:
        """未声明字段策略时规则仍可编译。"""
        from sr.adapters.legacy import YamlCodec

        rule = YamlCodec().decode(
            """
name: t
parse:
  - template: "{title}"
render:
  - template: "{title}"
"""
        )
        self.assertEqual(rule_compiler().compile(rule).fields, {})


if __name__ == "__main__":
    unittest.main()
