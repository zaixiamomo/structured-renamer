"""缺口的稳定 key、聚合和影响面。来源：docs/core-architecture.md#事实来源与缺口。"""

import unittest

from sr.core.resolution.gap import aggregate_gaps, make_gap


class GapAggregationTest(unittest.TestCase):
    """验证同一问题合并和不同问题排序。"""

    def test_same_scope_merges_blocks(self) -> None:
        """相同 scope、字段和代码的缺口合并并合并影响面。"""
        first = make_gap(
            subject="/a.txt",
            field="title",
            code="missing",
            scope="policy|field=title|code=missing",
            reason="缺少必要来源：media",
            blocks=("/a.txt",),
        )
        second = make_gap(
            subject="/b.txt",
            field="title",
            code="missing",
            scope="policy|field=title|code=missing",
            blocks=("/b.txt",),
        )
        (merged,) = aggregate_gaps((second, first))
        self.assertEqual(merged.key, first.key)
        self.assertEqual(merged.blocks, ("/a.txt", "/b.txt"))
        self.assertEqual(merged.reason, "缺少必要来源：media")

    def test_different_problems_sort_by_key(self) -> None:
        """不同缺口按稳定 key 排序。"""
        gaps = (
            make_gap(subject="/a", field="title", code="missing"),
            make_gap(subject="/a", field="height", code="missing"),
            make_gap(subject="/a", field="title", code="conflict"),
        )
        merged = aggregate_gaps(gaps)
        self.assertEqual(len(merged), 3)
        self.assertEqual([gap.key for gap in merged], sorted(gap.key for gap in merged))

    def test_first_reason_wins_when_merging(self) -> None:
        """合并时保留先出现的非空原因。"""
        first = make_gap(
            subject="/a",
            field="title",
            code="missing",
            scope="same",
            reason="",
        )
        second = make_gap(
            subject="/b",
            field="title",
            code="missing",
            scope="same",
            reason="缺少来源",
        )
        (merged,) = aggregate_gaps((first, second))
        self.assertEqual(merged.reason, "缺少来源")


if __name__ == "__main__":
    unittest.main()
