"""决策表的渲染、解析和非法输入。来源：README.md#人工决策。"""

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sr.application.batch import Batch
from sr.application.change import Change
from sr.application.gap import make_gap
from sr.cli.sheet import SheetError, format_sheet, parse_sheet


class SheetTest(unittest.TestCase):
    """验证决策表与任务之间的转换。"""

    def _batch(self, *, applied: bool = False) -> Batch:
        """构造一条带待决策字段的任务。"""
        root = Path.cwd()
        source = root / "A.txt"
        gap = make_gap(
            subject=str(source),
            field="year",
            code="missing",
            scope="selecting|field=year|code=missing",
            reason="渲染字段缺少可用来源：year",
            blocks=(str(source),),
        )
        return Batch(
            id="abcdef123456",
            dir=root,
            direction="forward",
            status="planned",
            updated=datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
            changes=(
                Change(
                    source=source,
                    target=root / "A-2024.txt",
                    temporary=None,
                    stamp=None,
                    gaps=() if applied else (gap,),
                    applied=applied,
                ),
            ),
            rule_text="name: t",
        )

    def _entry(self, subject: str, field: str, value: str) -> str:
        """构造一行决策表。"""
        return f"{json.dumps(subject, ensure_ascii=False)}:\n  {field}: {json.dumps(value, ensure_ascii=False)}\n"

    def test_format_contains_subject_reason_and_empty_value(self) -> None:
        """决策表包含任务说明、原因和空值占位。"""
        batch = self._batch()
        text = format_sheet(batch)
        source = str(batch.changes[0].source)
        self.assertIn("# 任务 abcdef12（待执行）", text)
        self.assertIn(json.dumps(source, ensure_ascii=False), text)
        self.assertIn("# 渲染字段缺少可用来源：year", text)
        self.assertIn('  year: ""', text)

    def test_empty_sheet_returns_no_answers(self) -> None:
        """空值表示不提交决策。"""
        batch = self._batch()
        self.assertEqual(parse_sheet(format_sheet(batch), batch), ())

    def test_filled_value_becomes_answer(self) -> None:
        """填写值后生成人工决策。"""
        batch = self._batch()
        source = str(batch.changes[0].source)
        answers = parse_sheet(self._entry(source, "year", "2024"), batch)
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers[0].subject, source)
        self.assertEqual(answers[0].field, "year")
        self.assertEqual(answers[0].value, "2024")

    def test_null_value_is_treated_as_empty(self) -> None:
        """null 与空串都表示清除决策。"""
        batch = self._batch()
        source = str(batch.changes[0].source)
        text = f"{json.dumps(source)}:\n  year: null\n"
        self.assertEqual(parse_sheet(text, batch), ())

    def test_unknown_subject_rejected(self) -> None:
        """不在任务中的文件被拒绝。"""
        batch = self._batch()
        with self.assertRaisesRegex(SheetError, "文件不在当前任务"):
            parse_sheet(self._entry("C:/other.txt", "year", "2024"), batch)

    def test_unknown_field_rejected(self) -> None:
        """不在待决策范围内的字段被拒绝。"""
        batch = self._batch()
        source = str(batch.changes[0].source)
        with self.assertRaisesRegex(SheetError, "字段不在当前任务"):
            parse_sheet(self._entry(source, "title", "x"), batch)

    def test_non_string_value_rejected(self) -> None:
        """决策值必须是字符串。"""
        batch = self._batch()
        source = str(batch.changes[0].source)
        text = f"{json.dumps(source)}:\n  year: 2024\n"
        with self.assertRaisesRegex(SheetError, "决策值必须是字符串"):
            parse_sheet(text, batch)

    def test_duplicate_key_rejected(self) -> None:
        """重复文件或字段键被拒绝。"""
        batch = self._batch()
        source = str(batch.changes[0].source)
        text = f'{json.dumps(source)}:\n  year: "2024"\n  year: "2025"\n'
        with self.assertRaisesRegex(SheetError, "重复"):
            parse_sheet(text, batch)

    def test_top_level_list_rejected(self) -> None:
        """顶层必须是映射。"""
        batch = self._batch()
        with self.assertRaisesRegex(SheetError, "顶层必须是"):
            parse_sheet("- item\n", batch)

    def test_applied_change_is_not_editable(self) -> None:
        """已执行文件不再出现在待决策范围。"""
        batch = self._batch(applied=True)
        source = str(batch.changes[0].source)
        with self.assertRaisesRegex(SheetError, "文件不在当前任务"):
            parse_sheet(self._entry(source, "year", "2024"), batch)

    def test_applied_change_is_not_listed(self) -> None:
        """没有待决策项时输出空表说明。"""
        text = format_sheet(self._batch(applied=True))
        self.assertIn("# 没有待决策项。", text)

    def test_empty_document_returns_nothing(self) -> None:
        """空文档表示没有任何决策。"""
        self.assertEqual(parse_sheet("", self._batch()), ())

    def test_invalid_yaml_rejected(self) -> None:
        """YAML 语法错误转换为 SheetError。"""
        with self.assertRaisesRegex(SheetError, "YAML 语法错误"):
            parse_sheet("[", self._batch())

    def test_non_string_key_rejected(self) -> None:
        """顶层键必须是字符串。"""
        with self.assertRaisesRegex(SheetError, "键必须是字符串"):
            parse_sheet("? [a, b]\n: value\n", self._batch())

    def test_fields_must_be_mapping(self) -> None:
        """文件下面是字段到值的映射。"""
        batch = self._batch()
        source = str(batch.changes[0].source)
        with self.assertRaisesRegex(SheetError, "字段映射"):
            parse_sheet(f"{json.dumps(source)}: [1, 2]\n", batch)

    def test_duplicate_file_key_rejected(self) -> None:
        """同一文件不能出现两次。"""
        batch = self._batch()
        source = str(batch.changes[0].source)
        text = (
            f'{json.dumps(source)}:\n  year: "2024"\n'
            f'{json.dumps(source)}:\n  year: "2025"\n'
        )
        with self.assertRaisesRegex(SheetError, "重复"):
            parse_sheet(text, batch)


if __name__ == "__main__":
    unittest.main()
