"""加工链的解析、顺序和清洗器边界。来源：docs/rule-reference.md#加工链。"""

import unittest

from sr.core.compilation.transform import (
    Transform,
    TransformCompiled,
    TransformCompiler,
)

_COMPILER = TransformCompiler()


def _compile(text: str) -> TransformCompiled:
    """编译一段加工链。"""
    return _COMPILER.compile(Transform(text))


class TransformTest(unittest.TestCase):
    """验证加工链编译和内置清洗器行为。"""

    def test_empty_expression_means_no_cleaner(self) -> None:
        """空加工链原样返回。"""
        self.assertEqual(_compile("   ").clean(" A "), " A ")

    def test_chain_runs_left_to_right(self) -> None:
        """加工链按书写顺序执行。"""
        cleaned = _compile('trim|lower|replace("a", "b")').clean(" Aa ")
        self.assertEqual(cleaned, "bb")

    def test_no_argument_call_is_same_as_name(self) -> None:
        """无参操作可以写名称或空调用。"""
        compiled = _compile("lower()")
        self.assertEqual(compiled.clean("ABC"), "abc")

    def test_unknown_step_rejected(self) -> None:
        """未知加工步骤在编译期失败。"""
        with self.assertRaisesRegex(ValueError, "未知加工步骤"):
            _compile("unknown")

    def test_non_constant_argument_rejected(self) -> None:
        """加工参数不能引用其他字段或表达式。"""
        with self.assertRaisesRegex(ValueError, "仅含常量位置参数"):
            _compile("replace(old, new)")

    def test_keyword_argument_rejected(self) -> None:
        """加工参数不接受关键字形式。"""
        with self.assertRaisesRegex(ValueError, "仅含常量位置参数"):
            _compile("zpad(width=3)")

    def test_pipe_inside_string_does_not_split_chain(self) -> None:
        """字符串参数中的竖线不拆成两个步骤。"""
        cleaned = _compile('replace("|", "_")').clean("a|b")
        self.assertEqual(cleaned, "a_b")

    def test_trim_lower_upper_capitalize(self) -> None:
        """基础大小写与空白清洗。"""
        self.assertEqual(_compile("trim").clean("  A  "), "A")
        self.assertEqual(_compile("lower").clean("AbC"), "abc")
        self.assertEqual(_compile("upper").clean("AbC"), "ABC")
        self.assertEqual(_compile("capitalize").clean("hELLO"), "Hello")

    def test_replace_all_occurrences(self) -> None:
        """replace 替换全部匹配子串。"""
        self.assertEqual(_compile('replace(" ", "_")').clean("a b c"), "a_b_c")

    def test_replace_rejects_empty_old(self) -> None:
        """replace 的待替换文本不能为空。"""
        with self.assertRaisesRegex(ValueError, "不能为空"):
            _compile('replace("", "_")')

    def test_zpad_pads_without_validating_digits(self) -> None:
        """zpad 只按文本补零，不校验数字。"""
        compiled = _compile("zpad(5)")
        self.assertEqual(compiled.clean("7"), "00007")
        self.assertEqual(compiled.clean("abc"), "00abc")
        self.assertEqual(compiled.clean("123456"), "123456")

    def test_zpad_keeps_empty_string_empty(self) -> None:
        """空字段不补零。"""
        self.assertEqual(_compile("zpad(3)").clean(""), "")

    def test_zpad_width_boundaries(self) -> None:
        """zpad 宽度限制在 0 到 10000。"""
        self.assertEqual(_compile("zpad(0)").clean("7"), "7")
        self.assertEqual(len(_compile("zpad(10000)").clean("7")), 10000)
        with self.assertRaisesRegex(ValueError, "0 到 10000"):
            _compile("zpad(10001)")
        # 负数字面量在 AST 中是 UnaryOp，加工 DSL 会在进入宽度校验前拒绝。
        with self.assertRaises(ValueError):
            _compile("zpad(-1)")

    def test_zpad_width_type_checked(self) -> None:
        """zpad 宽度必须是整数。"""
        with self.assertRaisesRegex(TypeError, "必须是整数"):
            _compile('zpad("3")')

    def test_date_format_parses_and_renders(self) -> None:
        """date_format 先解析再按输出格式生成。"""
        compiled = _compile('date_format("%Y-%m-%d", "%Y.%m.%d")')
        self.assertEqual(compiled.clean("2024-01-02"), "2024.01.02")

    def test_date_format_percent_escape(self) -> None:
        """date_format 支持百分号字面量。"""
        compiled = _compile('date_format("%Y%%", "%Y%%")')
        self.assertEqual(compiled.clean("2024%"), "2024%")

    def test_date_format_rejects_unknown_directive(self) -> None:
        """date_format 拒绝未声明的格式指令。"""
        with self.assertRaisesRegex(ValueError, "不支持的格式指令"):
            _compile('date_format("%Q", "%Y")')

    def test_date_format_rejects_invalid_date(self) -> None:
        """非法日期在清洗时报错。"""
        compiled = _compile('date_format("%Y-%m-%d", "%Y")')
        with self.assertRaises(ValueError):
            compiled.clean("2024-13-01")

    def test_cleaner_input_must_be_str(self) -> None:
        """清洗链拒绝非字符串输入。"""
        with self.assertRaisesRegex(TypeError, "清洗输入必须是 str"):
            _compile("lower").clean(1)

    def test_replace_requires_string_arguments(self) -> None:
        """replace 参数必须是字符串。"""
        with self.assertRaisesRegex(TypeError, "必须是字符串"):
            _compile('replace(1, "x")')
        with self.assertRaisesRegex(TypeError, "必须是字符串"):
            _compile('replace("a", 1)')

    def test_date_format_requires_string_formats(self) -> None:
        """date_format 的格式必须是字符串。"""
        with self.assertRaisesRegex(TypeError, "必须是字符串"):
            _compile('date_format(1, "%Y")')

    def test_date_format_rejects_empty_format(self) -> None:
        """date_format 的格式不能为空。"""
        with self.assertRaisesRegex(ValueError, "不能为空"):
            _compile('date_format("", "%Y")')


if __name__ == "__main__":
    unittest.main()
