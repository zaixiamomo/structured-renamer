"""模板定界、词段边界与非法声明。来源：docs/rule-reference.md#模板。"""

import unittest

from sr.core.compilation.template import (
    Delimiters,
    Template,
    TemplateCompiled,
    TemplateUsage,
)
from tests.support.compilers import template_compiler
from tests.support.delimiters import TEST_DELIMITERS


def _compile(
    text: str,
    usage: TemplateUsage = "parse",
    *,
    delimiters: Delimiters = TEST_DELIMITERS,
) -> TemplateCompiled:
    """用测试定界符编译一段模板文本。"""
    return template_compiler(delimiters).compile(Template(text=text), usage)


class TemplateTest(unittest.TestCase):
    """验证模板编译后的匹配、渲染和校验。"""

    def test_braces_extract_fields(self) -> None:
        """花括号定界符提取固定文字之间的字段。"""
        compiled = _compile("{category} - {index} - {title}")
        captures = compiled.match("Alpha - 1 - Sample A")
        self.assertIsNotNone(captures)
        assert captures is not None
        self.assertEqual(
            {name: value.value for name, value in captures.items()},
            {"category": "Alpha", "index": "1", "title": "Sample A"},
        )

    def test_configured_delimiters_apply_to_template(self) -> None:
        """全局定界符由编译器构造参数传入。"""
        compiled = _compile(
            "<category> - <index> - <title>",
            delimiters=Delimiters("<", ">"),
        )
        captures = compiled.match("Alpha - 1 - Sample A")
        self.assertIsNotNone(captures)
        assert captures is not None
        self.assertEqual(captures["category"].value, "Alpha")

    def test_configured_delimiter_can_be_escaped(self) -> None:
        """更换定界符后，转义仍然作用于当前定界符。"""
        compiled = _compile(
            r"\<title\>",
            delimiters=Delimiters("<", ">"),
        )
        self.assertIsNotNone(compiled.match("<title>"))

    def test_literal_only_parse_matches_exactly(self) -> None:
        """只有固定文字的解析模板要求完整相等。"""
        compiled = _compile("fixed")
        self.assertIsNotNone(compiled.match("fixed"))
        self.assertIsNone(compiled.match("fixed!"))
        self.assertIsNone(compiled.match(""))

    def test_literal_only_render_has_no_pattern(self) -> None:
        """只有固定文字的输出模板不生成匹配模式。"""
        compiled = _compile("fixed", "render")
        self.assertIsNone(compiled.pattern)

    def test_duplicate_field_rejected(self) -> None:
        """同一个解析模板不能重复普通字段。"""
        with self.assertRaisesRegex(ValueError, "重复字段名称"):
            _compile("{title} - {title}")

    def test_render_may_repeat_field(self) -> None:
        """输出模板可以多次引用同一个字段。"""
        compiled = _compile("{title}-{title}", "render")
        self.assertEqual(len(compiled.parts), 3)

    def test_ignore_token_captures_nothing(self) -> None:
        """忽略词段匹配并丢弃文本。"""
        compiled = _compile("[{_}] {title}")
        captures = compiled.match("[A] Title")
        self.assertIsNotNone(captures)
        assert captures is not None
        self.assertEqual(tuple(captures), ("title",))

    def test_ignore_token_can_repeat(self) -> None:
        """忽略词段可以多次出现。"""
        compiled = _compile("{_} - {_} - {title}")
        captures = compiled.match("a - b - T")
        self.assertIsNotNone(captures)
        assert captures is not None
        self.assertEqual(captures["title"].value, "T")

    def test_ignore_token_with_class(self) -> None:
        """忽略词段可以限定字符类别。"""
        compiled = _compile("{_=digits} - {title}")
        self.assertIsNotNone(compiled.match("123 - T"))
        self.assertIsNone(compiled.match("abc - T"))

    def test_ignore_token_rejects_transform(self) -> None:
        """忽略词段不能附加加工链。"""
        with self.assertRaisesRegex(ValueError, "忽略词段不支持加工链"):
            _compile("{_:trim}")

    def test_ignore_token_rejected_in_render(self) -> None:
        """忽略词段只能用于解析模板。"""
        with self.assertRaisesRegex(ValueError, "忽略词段只能用于 parse"):
            _compile("{_}", "render")

    def test_empty_delimiter_rejected(self) -> None:
        """定界符不能为空。"""
        with self.assertRaisesRegex(ValueError, "必须是单个字符"):
            Delimiters("", "}")

    def test_multi_char_delimiter_rejected(self) -> None:
        """定界符必须是单个字符。"""
        with self.assertRaisesRegex(ValueError, "必须是单个字符"):
            Delimiters("<<", ">>")

    def test_reserved_delimiter_rejected(self) -> None:
        """路径和转义符号不能作为定界符。"""
        for value in ("/", "\\"):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ValueError, "保留字符"),
            ):
                Delimiters(value, "}")

    def test_unclosed_token_rejected(self) -> None:
        """缺少闭合定界符时编译失败。"""
        with self.assertRaisesRegex(ValueError, "缺少闭合定界符"):
            _compile("{title")

    def test_non_greedy_split_prefers_shorter_leading_field(self) -> None:
        """无类别相邻字段让前面的字段尽量短。"""
        compiled = _compile("{category}{index}")
        captures = compiled.match("Alpha1")
        self.assertIsNotNone(captures)
        assert captures is not None
        self.assertEqual(captures["category"].value, "A")
        self.assertEqual(captures["index"].value, "lpha1")

    def test_class_boundary_changes_split(self) -> None:
        """带类别的前置字段可以吃掉连续字母。"""
        compiled = _compile("{category}{index=digits}")
        captures = compiled.match("Alpha1")
        self.assertIsNotNone(captures)
        assert captures is not None
        self.assertEqual(captures["category"].value, "Alpha")
        self.assertEqual(captures["index"].value, "1")

    def test_adjacent_digit_fields_use_non_greedy_split(self) -> None:
        """相邻数字字段不会自动按固定宽度切分。"""
        compiled = _compile("{left=digits}{right=digits}")
        captures = compiled.match("0102")
        self.assertIsNotNone(captures)
        assert captures is not None
        self.assertEqual(captures["left"].value, "0")
        self.assertEqual(captures["right"].value, "102")

    def test_class_is_checked_before_transform(self) -> None:
        """匹配边界先于词段加工，空格不能进入数字类别。"""
        compiled = _compile("{index=digits:trim}")
        self.assertIsNone(compiled.match(" 1"))

    def test_same_delimiter_rejected(self) -> None:
        """开闭定界符相同时直接失败。"""
        with self.assertRaisesRegex(ValueError, "定界符不能相同"):
            Delimiters('"', '"')

    def test_escape_makes_braces_literal(self) -> None:
        """反斜杠转义让花括号成为字面量。"""
        compiled = _compile(r"Show \{v2\} - 01")
        captures = compiled.match("Show {v2} - 01")
        self.assertIsNotNone(captures)
        self.assertEqual(captures, {})

    def test_escape_makes_path_symbol_literal(self) -> None:
        """路径保留符号需要转义后才能作为字面量。"""
        compiled = _compile(r"a\/b")
        self.assertIsNotNone(compiled.match("a/b"))

    def test_escape_makes_backslash_literal(self) -> None:
        """反斜杠本身也要转义。"""
        compiled = _compile(r"a\\b")
        self.assertIsNotNone(compiled.match("a\\b"))

    def test_invalid_escape_rejected(self) -> None:
        """只允许转义保留字符和定界符。"""
        with self.assertRaisesRegex(ValueError, "非法转义序列"):
            _compile(r"a\b")

    def test_unescaped_path_symbol_rejected(self) -> None:
        """路径保留符号未转义时拒绝编译。"""
        with self.assertRaisesRegex(ValueError, "路径保留符号"):
            _compile("a/b")

    def test_unexpected_close_delimiter_rejected(self) -> None:
        """词段外的闭合定界符必须转义。"""
        with self.assertRaisesRegex(ValueError, "意外的闭合定界符"):
            _compile("a}b")


if __name__ == "__main__":
    unittest.main()
