"""引擎观测到宿主改动的判决测试。"""

import unittest
from pathlib import Path

from sr.application.change import FileStamp
from sr.application.errors import ApplicationError, EngineError, UnmatchedError
from sr.application.policy import require_all_planned, to_change
from sr.model.evaluation import Blocked, Failed, Produced, Skipped, Unmatched
from sr.model.gap import make_gap


class StubFileSystem:
    """只为 stat 提供固定快照的文件系统替身。"""

    def __init__(self, stamp: FileStamp | None = None) -> None:
        self.stamp = stamp
        self.failure: Exception | None = None

    def stat(self, path: Path) -> FileStamp:
        """返回预设快照或抛出预设错误。"""
        if self.failure is not None:
            raise self.failure
        assert self.stamp is not None
        return self.stamp


STAMP = FileStamp(parent=(1, 2), file=(3, 4), size=1, modified_ns=2)
PATH = Path("C:/root/a.txt")


class ToChangeTest(unittest.TestCase):
    """逐种观测变体的目标与错误映射。"""

    def test_produced_keeps_suffix(self) -> None:
        """产出名称主体时保留原后缀。"""
        change = to_change(
            PATH,
            Produced(stem="new"),
            None,
            filesystem=StubFileSystem(STAMP),
        )
        self.assertEqual(change.target, Path("C:/root/new.txt"))
        self.assertIsNone(change.error)

    def test_invalid_name_becomes_error(self) -> None:
        """非法名称写回错误而不是抛出。"""
        change = to_change(
            PATH,
            Produced(stem="bad/name"),
            None,
            filesystem=StubFileSystem(STAMP),
        )
        self.assertIsNone(change.target)
        self.assertIsInstance(change.error, ValueError)

    def test_blocked_keeps_gaps(self) -> None:
        """阻断保留缺口并携带展示消息。"""
        gap = make_gap(subject=str(PATH), field="tag", code="missing")
        change = to_change(
            PATH,
            Blocked(gaps=(gap,), message="缺少字段"),
            None,
            filesystem=StubFileSystem(STAMP),
        )
        self.assertIsNone(change.target)
        self.assertEqual(change.gaps, (gap,))
        self.assertEqual(str(change.error), "缺少字段")

    def test_unmatched_maps_to_unmatched_error(self) -> None:
        """未匹配转换为专用错误并保留阶段。"""
        change = to_change(
            PATH,
            Unmatched("没有分支", stage="matching"),
            None,
            filesystem=StubFileSystem(STAMP),
        )
        self.assertIsInstance(change.error, UnmatchedError)
        self.assertEqual(change.error.stage, "matching")

    def test_failed_maps_to_engine_error(self) -> None:
        """引擎失败转换为通用引擎错误。"""
        change = to_change(
            PATH,
            Failed("解析失败", stage="parse"),
            None,
            filesystem=StubFileSystem(STAMP),
        )
        self.assertIsInstance(change.error, EngineError)
        self.assertEqual(change.error.stage, "parse")

    def test_skipped_has_no_error(self) -> None:
        """跳过不产生错误或目标。"""
        change = to_change(
            PATH,
            Skipped("按规则跳过"),
            None,
            filesystem=StubFileSystem(STAMP),
        )
        self.assertIsNone(change.target)
        self.assertIsNone(change.error)

    def test_stat_failure_falls_back_to_previous(self) -> None:
        """读取快照失败时沿用上一次快照并记录错误。"""
        previous = to_change(
            PATH,
            Produced(stem="new"),
            None,
            filesystem=StubFileSystem(STAMP),
        )
        filesystem = StubFileSystem()
        filesystem.failure = OSError("stat 失败")
        change = to_change(PATH, Produced(stem="new"), previous, filesystem=filesystem)
        self.assertEqual(change.stamp, STAMP)
        self.assertIsInstance(change.error, OSError)


class RequireAllPlannedTest(unittest.TestCase):
    """严格计划对可补证缺口与结构缺口的不同处理。"""

    def _change(self, evaluation, gap_field=None):
        if gap_field is not None:
            gap = make_gap(subject=str(PATH), field=gap_field, code="missing")
            evaluation = Blocked(gaps=(gap,))
        return to_change(PATH, evaluation, None, filesystem=StubFileSystem(STAMP))

    def test_field_gap_is_allowed(self) -> None:
        """字段级缺口允许进入计划。"""
        require_all_planned((self._change(Produced("new"), gap_field="tag"),))

    def test_structural_gap_is_rejected(self) -> None:
        """规则结构缺口中止计划。"""
        with self.assertRaises(ApplicationError):
            require_all_planned((self._change(Produced("new"), gap_field="parse"),))

    def test_failure_is_rejected(self) -> None:
        """失败成员中止计划。"""
        with self.assertRaises(ApplicationError):
            require_all_planned((self._change(Failed("boom")),))
