"""条件表达式的运算、文件和错误边界。来源：docs/rule-reference.md#条件。"""

import unittest
from pathlib import Path

from sr.core.compilation.condition import Condition, ConditionCompiler
from sr.core.runtime.state import FileState


class ConditionTest(unittest.TestCase):
    """验证条件支持的运算、系统字段和拒绝语法。"""

    def _compile(self, text: str):
        """编译一条条件表达式。"""
        return ConditionCompiler().compile(Condition(text))

    def test_equality_and_inequality(self) -> None:
        """字符串相等与不等。"""
        self.assertTrue(self._compile('index == "1"').evaluate({"index": "1"}))
        self.assertFalse(self._compile('index == "1"').evaluate({"index": "01"}))
        self.assertTrue(self._compile('index != "1"').evaluate({"index": "01"}))

    def test_membership_in_list(self) -> None:
        """字段值属于或不属于候选列表。"""
        condition = self._compile('tag in ["A", "B"]')
        self.assertTrue(condition.evaluate({"tag": "A"}))
        self.assertFalse(condition.evaluate({"tag": "C"}))
        self.assertTrue(self._compile('tag not in ["A"]').evaluate({"tag": "C"}))

    def test_substring_membership(self) -> None:
        """左值在右值中按子串判断。"""
        self.assertTrue(
            self._compile('"Sample" in title').evaluate({"title": "Sample A"})
        )

    def test_exists_only_checks_presence(self) -> None:
        """exists 不要求字段非空。"""
        self.assertTrue(self._compile("exists(tag)").evaluate({"tag": ""}))
        self.assertFalse(self._compile("exists(tag)").evaluate({}))

    def test_and_short_circuits_missing_field(self) -> None:
        """and 遇到假值后不再读取后面的字段。"""
        condition = self._compile('exists(tag) and tag == "A"')
        self.assertFalse(condition.evaluate({}))

    def test_or_short_circuits_missing_field(self) -> None:
        """or 遇到真值后不再读取后面的字段。"""
        condition = self._compile('exists(tag) or tag == "A"')
        self.assertTrue(condition.evaluate({"tag": "B"}))

    def test_not_negates(self) -> None:
        """not 取反。"""
        self.assertTrue(self._compile('not tag == "A"').evaluate({"tag": "B"}))

    def test_file_suffix_is_lowercase(self) -> None:
        """file.suffix 返回小写后缀。"""
        file = FileState(path=Path.cwd() / "Show.S01E01.MKV")
        self.assertTrue(self._compile('file.suffix == ".mkv"').evaluate({}, file=file))

    def test_file_name_stem_and_parent_name(self) -> None:
        """file 属性读取原文件信息。"""
        path = Path.cwd() / "Show.S01E01.mkv"
        file = FileState(path=path)
        self.assertTrue(
            self._compile(f'file.name == "{path.name}"').evaluate({}, file=file)
        )
        self.assertTrue(
            self._compile(f'file.stem == "{path.stem}"').evaluate({}, file=file)
        )
        self.assertTrue(
            self._compile(f'file.parent_name == "{path.parent.name}"').evaluate(
                {}, file=file
            )
        )

    def test_no_suffix_is_empty_but_exists(self) -> None:
        """无后缀时 file.suffix 为空串，exists 仍为真。"""
        file = FileState(path=Path.cwd() / ".env")
        self.assertTrue(self._compile('file.suffix == ""').evaluate({}, file=file))
        self.assertFalse(self._compile('file.suffix != ""').evaluate({}, file=file))
        self.assertTrue(self._compile("exists(file.suffix)").evaluate({}, file=file))

    def test_missing_field_direct_read_raises(self) -> None:
        """直接读取缺失字段会报错。"""
        with self.assertRaises(KeyError):
            self._compile('title == "A"').evaluate({})

    def test_unsupported_comparison_rejected(self) -> None:
        """不支持大小比较。"""
        with self.assertRaisesRegex(ValueError, "不支持的比较运算"):
            self._compile('index > "1"')

    def test_chained_comparison_rejected(self) -> None:
        """不支持连续比较。"""
        with self.assertRaisesRegex(ValueError, "不支持连续比较"):
            self._compile('a == "1" == b')

    def test_other_function_call_rejected(self) -> None:
        """exists 以外的函数调用不支持。"""
        with self.assertRaisesRegex(ValueError, "不支持的条件表达式"):
            self._compile("len(tag)")

    def test_empty_or_multiline_rejected(self) -> None:
        """条件必须是非空单行表达式。"""
        for text in ("", "   ", 'a == "1"\nb == "2"'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "单行"):
                self._compile(text)

    def test_non_string_literal_rejected(self) -> None:
        """比较值只能是字段、字符串或字符串列表。"""
        with self.assertRaisesRegex(ValueError, "只支持字段、字符串和字符串列表"):
            self._compile("index == 1")

    def test_non_string_list_item_rejected(self) -> None:
        """候选列表只能包含字符串。"""
        with self.assertRaisesRegex(ValueError, "候选列表只能包含字符串"):
            self._compile("tag in [1, 2]")

    def test_keyword_field_cannot_be_referenced(self) -> None:
        """关键字字段名不能在条件中直接引用。"""
        with self.assertRaises(SyntaxError):
            self._compile('class == "x"')

    def test_unknown_file_attribute_rejected(self) -> None:
        """未声明的 file.* 属性被拒绝。"""
        with self.assertRaisesRegex(ValueError, "未知文件属性"):
            self._compile('file.unknown == "x"')


if __name__ == "__main__":
    unittest.main()
