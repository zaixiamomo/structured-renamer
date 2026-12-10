"""捕获类别与类型转换的边界。来源：docs/rule-reference.md#字符类别与匹配边界。"""

import unittest

from sr.core.compilation.classify import (
    Classify,
    ClassifyCompiled,
    ClassifyCompiler,
)
from sr.core.compilation.convert import Convert, ConvertCompiler

_CLASSIFY = ClassifyCompiler()
_CONVERT = ConvertCompiler()


def _classify(text: str) -> ClassifyCompiled:
    """编译类别表达式。"""
    return _CLASSIFY.compile(Classify(text))


class ClassifyTest(unittest.TestCase):
    """验证类别范围、并集和字符判断。"""

    def test_digits_range_and_size(self) -> None:
        """digits 只覆盖 0-9。"""
        compiled = _classify("digits")
        self.assertEqual(compiled.ranges, "0-9")
        self.assertEqual(compiled.size, 10)
        self.assertTrue(compiled.matches("5"))
        self.assertFalse(compiled.matches("a"))

    def test_union_ranges(self) -> None:
        """斜杠表示类别并集。"""
        compiled = _classify("en/digits")
        self.assertEqual(compiled.size, 62)
        self.assertTrue(compiled.matches("A"))
        self.assertTrue(compiled.matches("5"))
        self.assertFalse(compiled.matches(" "))

    def test_chinese_range_size(self) -> None:
        """cn 覆盖常用汉字区间。"""
        compiled = _classify("cn")
        self.assertEqual(compiled.size, 0x9FFF - 0x4E00 + 1)
        self.assertTrue(compiled.matches("标"))
        self.assertFalse(compiled.matches("A"))

    def test_overlapping_ranges_are_counted_once(self) -> None:
        """重复范围不会重复计算大小。"""
        self.assertEqual(_classify("en/en").size, 52)

    def test_empty_class_matches_any_char(self) -> None:
        """空类别表示不限制字符。"""
        self.assertTrue(ClassifyCompiled(()).matches("任"))
        self.assertTrue(ClassifyCompiled(()).matches(" "))

    def test_unknown_class_rejected(self) -> None:
        """未知类别在编译期失败。"""
        for expression in ("unknown", "en/unknown"):
            with (
                self.subTest(expression=expression),
                self.assertRaisesRegex(ValueError, "未知捕获类别"),
            ):
                _classify(expression)


class IntegerTest(unittest.TestCase):
    """验证整数转换器的文本语义。"""

    def test_forward_accepts_sign_and_whitespace(self) -> None:
        """int 按 Python 十进制规则接受符号和首尾空白。"""
        converter = _CONVERT.compile(Convert("int"))
        self.assertEqual(converter.forward("01"), 1)
        self.assertEqual(converter.forward("-3"), -3)
        self.assertEqual(converter.forward(" 1 "), 1)

    def test_forward_rejects_non_integer_text(self) -> None:
        """小数文本不能转换。"""
        with self.assertRaises(ValueError):
            _CONVERT.compile(Convert("int")).forward("1.5")

    def test_forward_rejects_non_string(self) -> None:
        """转换输入必须是字符串。"""
        with self.assertRaisesRegex(TypeError, "转换输入必须是 str"):
            _CONVERT.compile(Convert("int")).forward(1)

    def test_backward_returns_text(self) -> None:
        """整数转回十进制文本。"""
        self.assertEqual(_CONVERT.compile(Convert("int")).backward(12), "12")

    def test_backward_rejects_non_integer(self) -> None:
        """反向转换输入必须是整数。"""
        with self.assertRaisesRegex(TypeError, "反向转换输入必须是 int"):
            _CONVERT.compile(Convert("int")).backward("12")

    def test_unknown_converter_rejected(self) -> None:
        """未知转换器在编译期失败。"""
        with self.assertRaisesRegex(ValueError, "未知转换类型"):
            _CONVERT.compile(Convert("unknown"))

    def test_name_is_stripped(self) -> None:
        """转换器名称接受首尾空白。"""
        self.assertEqual(_CONVERT.compile(Convert(" int ")).forward("7"), 7)


if __name__ == "__main__":
    unittest.main()
