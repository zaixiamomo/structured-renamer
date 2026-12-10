"""任务和历史的人类可读与 JSON 呈现。"""

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sr.application.answer import Answer
from sr.application.batch import Batch
from sr.application.change import Change, FileStamp
from sr.application.gap import make_gap
from sr.application.ledger import HistoryEntry
from sr.cli.report import (
    format_batch,
    format_batch_json,
    format_failure,
    format_history,
    format_history_json,
    format_notice,
    format_unfinished,
)

_ROOT = Path.cwd()
_STAMP = FileStamp(parent=(1, 1), file=(2, 2), size=1, modified_ns=1)


def _change(
    name: str,
    *,
    target: str | None = None,
    applied: bool = False,
    error: Exception | None = None,
    gaps=(),
    directory: Path | None = None,
) -> Change:
    """构造一个测试成员。"""
    base = _ROOT if directory is None else directory
    source = base / name
    return Change(
        source=source,
        target=None if target is None else base / target,
        temporary=None,
        stamp=_STAMP,
        error=error,
        gaps=gaps,
        applied=applied,
    )


def _batch(
    changes: tuple[Change, ...],
    *,
    status: str = "planned",
    direction: str = "forward",
    answers: tuple[Answer, ...] = (),
) -> Batch:
    """构造一个测试任务。"""
    return Batch(
        id="abcdef123456",
        dir=_ROOT,
        direction=direction,
        status=status,
        updated=datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
        changes=changes,
        answers=answers,
    )


class BatchReportTest(unittest.TestCase):
    """验证任务树的改名、错误、阻断和提示。"""

    def test_renamed_tree_and_counts(self) -> None:
        """改名成员显示旧名、新名和统计。"""
        batch = _batch((_change("a.txt", target="b.txt"),))
        text = format_batch(batch, color=False)
        self.assertIn("a.txt", text)
        self.assertIn("b.txt", text)
        self.assertIn("文件总数：1", text)
        self.assertIn("待执行：1", text)
        self.assertIn("sr apply abcdef12", text)
        self.assertNotIn("\x1b", text)

    def test_nested_directory_tree(self) -> None:
        """目录分支按层级展开。"""
        directory = _ROOT / "anime" / "Show"
        batch = _batch(
            (
                Change(
                    source=directory / "a.txt",
                    target=directory / "b.txt",
                    temporary=None,
                    stamp=_STAMP,
                ),
            )
        )
        text = format_batch(batch, color=False)
        self.assertIn("anime/", text)
        self.assertIn("Show/", text)
        self.assertIn("└──", text)

    def test_blocked_member_shows_reason(self) -> None:
        """阻断成员显示问题代码和原因。"""
        gap = make_gap(
            subject=str(_ROOT / "a.txt"),
            field="title",
            code="missing",
            reason="缺少必要来源：media",
        )
        batch = _batch((_change("a.txt", gaps=(gap,)),))
        text = format_batch(batch, color=False)
        self.assertIn("阻断：missing", text)
        self.assertIn("缺少必要来源：media", text)
        self.assertIn("阻断：1", text)
        self.assertIn("sr edit abcdef12", text)

    def test_multiple_gaps_show_field_details(self) -> None:
        """多个缺口按字段列出原因。"""
        first = make_gap(
            subject=str(_ROOT / "a.txt"),
            field="title",
            code="missing",
            reason="缺少标题",
            scope="s1",
        )
        second = make_gap(
            subject=str(_ROOT / "a.txt"),
            field="height",
            code="missing",
            reason="缺少高度",
            scope="s2",
        )
        batch = _batch((_change("a.txt", gaps=(first, second)),))
        text = format_batch(batch)
        self.assertIn("title：缺少标题", text)
        self.assertIn("height：缺少高度", text)

    def test_failed_member_shows_error(self) -> None:
        """失败成员显示异常类型和消息。"""
        batch = _batch((_change("a.txt", error=ValueError("boom")),))
        text = format_batch(batch)
        self.assertIn("ValueError: boom", text)
        self.assertIn("失败：1", text)
        self.assertIn("重新 plan", text)

    def test_unchanged_member_is_skipped(self) -> None:
        """未变化成员按跳过统计。"""
        batch = _batch((_change("a.txt", target="a.txt"),))
        text = format_batch(batch)
        self.assertIn("跳过：1", text)
        self.assertIn("没有需要改名的文件", text)

    def test_applied_and_undone_hints(self) -> None:
        """已执行和已撤销给出下一步命令。"""
        applied = _batch(
            (
                _change(
                    "a.txt",
                    target="b.txt",
                    applied=True,
                ),
            ),
            status="applied",
        )
        text = format_batch(applied)
        self.assertIn("成功：1", text)
        self.assertIn("任务已执行", text)
        undone = _batch(
            (_change("a.txt", target="b.txt"),),
            status="undone",
            direction="backward",
        )
        text = format_batch(undone)
        self.assertIn("<-", text)
        self.assertIn("sr redo abcdef12", text)

    def test_running_hint(self) -> None:
        """中断任务提示 undo/redo。"""
        batch = _batch((_change("a.txt", target="b.txt"),), status="running")
        text = format_batch(batch)
        self.assertIn("任务执行中断", text)
        self.assertIn("sr undo abcdef12", text)
        self.assertIn("sr redo abcdef12", text)

    def test_blocked_and_failed_hint(self) -> None:
        """同时存在阻断和失败时提示两者数量。"""
        gap = make_gap(
            subject=str(_ROOT / "a.txt"),
            field="title",
            code="missing",
        )
        batch = _batch(
            (
                _change("a.txt", gaps=(gap,)),
                _change("b.txt", error=ValueError("boom")),
            )
        )
        text = format_batch(batch)
        self.assertIn("还有 1 个文件待决策、1 个文件失败", text)

    def test_partial_hint_points_to_show(self) -> None:
        """没有待执行项但仍有内容时提示 show。"""
        batch = _batch(
            (_change("a.txt", target="b.txt", applied=True),),
            status="partial",
        )
        self.assertIn("sr show abcdef12", format_batch(batch))

    def test_non_moveable_change_stays_gray(self) -> None:
        """缺少快照的成员只显示旧名。"""
        change = Change(
            source=_ROOT / "a.txt",
            target=_ROOT / "b.txt",
            temporary=None,
            stamp=None,
        )
        text = format_batch(_batch((change,)))
        self.assertIn("a.txt", text)
        self.assertNotIn("b.txt", text)

    def test_answers_are_listed(self) -> None:
        """人工决策单独列出。"""
        batch = _batch(
            (_change("a.txt", target="b.txt"),),
            answers=(Answer(subject=str(_ROOT / "a.txt"), field="title", value="A"),),
        )
        text = format_batch(batch)
        self.assertIn("已决策：", text)
        self.assertIn("title=A", text)

    def test_color_adds_ansi(self) -> None:
        """color=True 添加 ANSI 转义。"""
        batch = _batch((_change("a.txt", target="b.txt"),))
        self.assertIn("\x1b", format_batch(batch, color=True))

    def test_batch_json_document(self) -> None:
        """JSON 包含任务摘要、成员、缺口和决策。"""
        gap = make_gap(
            subject=str(_ROOT / "a.txt"),
            field="title",
            code="missing",
            reason="缺少",
        )
        batch = _batch(
            (_change("a.txt", gaps=(gap,), error=ValueError("boom")),),
            answers=(Answer(subject=str(_ROOT / "a.txt"), field="title", value="A"),),
        )
        document = json.loads(format_batch_json(batch))
        self.assertEqual(document["id"], "abcdef123456")
        self.assertEqual(document["counts"]["blocked"], 1)
        self.assertEqual(document["answers"][0]["field"], "title")
        self.assertEqual(document["gaps"][0]["code"], "missing")
        self.assertEqual(document["changes"][0]["error"]["type"], "ValueError")


class HistoryReportTest(unittest.TestCase):
    """验证历史摘要和提示文本。"""

    def test_history_lines_and_empty(self) -> None:
        """历史按状态显示标签，空历史显示提示。"""
        planned = _batch(())
        entries = (
            HistoryEntry(planned, False),
            HistoryEntry(
                _batch((), status="undone"),
                True,
            ),
            HistoryEntry(_batch((), status="partial"), False),
            HistoryEntry(_batch((), status="running"), False),
        )
        text = format_history(entries)
        self.assertIn("待执行", text)
        self.assertIn("可重做", text)
        self.assertIn("部分完成", text)
        self.assertIn("未完成", text)
        self.assertEqual(format_history(()), "没有任务记录")

    def test_unfinished_notice(self) -> None:
        """未完成任务提示包含恢复命令。"""
        batch = _batch((), status="running")
        text = format_unfinished(batch)
        self.assertIn("检测到未完成的任务", text)
        self.assertIn("sr undo abcdef12", text)
        self.assertIn("sr redo abcdef12", text)

    def test_notice_and_failure(self) -> None:
        """提示和意外错误使用不同前缀。"""
        self.assertEqual(format_notice("提示"), "提示")
        self.assertEqual(format_failure("坏了"), "错误：坏了")
        self.assertIn("\x1b", format_failure("坏了", color=True))

    def test_history_json(self) -> None:
        """历史 JSON 是摘要列表并带 redoable。"""
        document = json.loads(format_history_json((HistoryEntry(_batch(()), True),)))
        self.assertEqual(len(document), 1)
        self.assertTrue(document[0]["redoable"])
        self.assertEqual(document[0]["short_id"], "abcdef12")


if __name__ == "__main__":
    unittest.main()
