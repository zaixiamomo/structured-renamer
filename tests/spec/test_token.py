"""词段表达式、限定符和用途差异。来源：docs/rule-reference.md#词段。"""

import unittest

from sr.core.compilation.token import Token, TokenCompiled, TokenUsage
from tests.support.compilers import token_compiler

_TOKENS = token_compiler()


def _compile(expression: str, usage: TokenUsage) -> TokenCompiled:
    """编译一个词段表达式。"""
    return _TOKENS.compile(Token(expression), usage)


class TokenTest(unittest.TestCase):
    """验证词段解析和 transform/convert 两种编译用途。"""

    def test_parse_name_qualifier_and_transform(self) -> None:
        """词段表达式拆成名称、限定符和加工链。"""
        token = Token("index=digits:zpad(3)")
        self.assertEqual(token.name, "index")
        self.assertEqual(token.qualifier, "digits")
        self.assertEqual(token.transform.text, "zpad(3)")

    def test_plain_name_has_no_qualifier(self) -> None:
        """不带限定符时只保存名称。"""
        token = Token("title")
        self.assertEqual(token.name, "title")
        self.assertIsNone(token.qualifier)
        self.assertEqual(token.transform.text, "")

    def test_python_keyword_is_valid_name(self) -> None:
        """Python 关键字可以作为字段名。"""
        self.assertEqual(Token("class").name, "class")

    def test_ignore_name_is_valid(self) -> None:
        """下划线是合法的忽略词段名。"""
        self.assertEqual(Token("_").name, "_")

    def test_invalid_names_rejected(self) -> None:
        """名称必须是合法标识符。"""
        for expression in ("1abc", "a-b", "a b", "a.b", ""):
            with (
                self.subTest(expression=expression),
                self.assertRaisesRegex(ValueError, "非法词段名称"),
            ):
                Token(expression)

    def test_transform_usage_attaches_classifier(self) -> None:
        """解析模板的词段按限定符建立字符类别。"""
        compiled = _compile("index=digits", "transform")
        self.assertIsNotNone(compiled.classify)
        assert compiled.classify is not None
        self.assertEqual(compiled.classify.ranges, "0-9")
        self.assertIsNone(compiled.convert)
        self.assertTrue(compiled.matches("5"))
        self.assertFalse(compiled.matches("a"))

    def test_unqualified_transform_matches_any_char(self) -> None:
        """没有限定符时不限制字符。"""
        compiled = _compile("title", "transform")
        self.assertTrue(compiled.matches("任"))

    def test_convert_usage_selects_converter(self) -> None:
        """分组词段按限定符选择转换器。"""
        compiled = _compile("index=int", "convert")
        self.assertIsNone(compiled.classify)
        self.assertIsNotNone(compiled.convert)
        assert compiled.convert is not None
        self.assertEqual(compiled.convert.forward("01"), 1)

    def test_convert_without_qualifier_keeps_text(self) -> None:
        """不写限定符时分组词段保持文本。"""
        compiled = _compile("index", "convert")
        self.assertIsNone(compiled.convert)
        self.assertEqual(compiled.apply("01", convert=True), "01")

    def test_unknown_class_rejected(self) -> None:
        """未知捕获类别在编译期失败。"""
        with self.assertRaisesRegex(ValueError, "未知捕获类别"):
            _compile("index=unknown", "transform")

    def test_unknown_converter_rejected(self) -> None:
        """未知转换器在编译期失败。"""
        with self.assertRaisesRegex(ValueError, "未知转换类型"):
            _compile("index=unknown", "convert")

    def test_ignore_token_rejected_for_convert(self) -> None:
        """忽略词段不能用于分组或扩展接线。"""
        with self.assertRaisesRegex(ValueError, "忽略词段只能用于 parse"):
            _compile("_", "convert")

    def test_unknown_usage_rejected(self) -> None:
        """未知用途直接报错。"""
        with self.assertRaisesRegex(ValueError, "未知词段用途"):
            _compile("title", "other")

    def test_convert_token_has_no_char_classifier(self) -> None:
        """转换用词段不支持字符类别判断。"""
        with self.assertRaisesRegex(ValueError, "不支持字符类别匹配"):
            _compile("index=int", "convert").matches("1")

    def test_non_string_expression_rejected(self) -> None:
        """词段表达式必须是字符串。"""
        with self.assertRaisesRegex(TypeError, "词段必须是字符串"):
            Token(1)

    def test_expression_wrapper_rejected(self) -> None:
        """不支持 expression 包装对象。"""
        with self.assertRaisesRegex(ValueError, "expression 包装"):
            Token.model_validate({"expression": "title"})


if __name__ == "__main__":
    unittest.main()
