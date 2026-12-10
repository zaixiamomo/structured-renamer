"""分组词段、类型转换和划分器。来源：docs/rule-reference.md#分组。"""

import unittest
from pathlib import Path

from sr.core.compilation.group import Group, GroupCompiled
from sr.core.compilation.partition import (
    Partition,
    PartitionCompiled,
    PartitionCompiler,
)
from sr.core.contracts.values import TokenValue
from sr.core.strategies.partitioners import All, Any, EditDistance, Equal
from tests.support.compilers import group_compiler

_PARTITIONS = PartitionCompiler()
_GROUPS = group_compiler()


def _partition(text: str) -> PartitionCompiled:
    """编译划分表达式。"""
    return _PARTITIONS.compile(Partition(text))


def _group(**fields: object) -> GroupCompiled:
    """编译分组声明。"""
    return _GROUPS.compile(Group(**fields))


class PartitionTest(unittest.TestCase):
    """验证划分表达式编译和内置划分器行为。"""

    def test_simple_partitioner_names(self) -> None:
        """名称和空调用都编译为对应划分器。"""
        self.assertEqual(_partition("equal").partitioner.name, "equal")
        self.assertEqual(_partition("equal()").partitioner.name, "equal")
        self.assertEqual(
            _partition("edit_distance(1)").partitioner.name,
            "edit_distance",
        )

    def test_composite_partitioners(self) -> None:
        """any/all 递归编译子划分器。"""
        for expression in ("any(equal, edit_distance(1))", "all(equal)"):
            with self.subTest(expression=expression):
                compiled = _partition(expression).partitioner
                self.assertIn(compiled.name, ("any", "all"))

    def test_unknown_partitioner_rejected(self) -> None:
        """未知划分器在编译期失败。"""
        with self.assertRaisesRegex(ValueError, "未知划分器"):
            _partition("unknown")

    def test_empty_composite_rejected(self) -> None:
        """any/all 至少需要一个子划分器。"""
        for expression in ("any()", "all()"):
            with (
                self.subTest(expression=expression),
                self.assertRaisesRegex(ValueError, "至少需要一个"),
            ):
                _partition(expression)

    def test_non_literal_argument_rejected(self) -> None:
        """划分器参数必须是字面量。"""
        with self.assertRaisesRegex(ValueError, "参数必须是字面量"):
            _partition("edit_distance(threshold)")

    def test_non_call_expression_rejected(self) -> None:
        """划分表达式只能是名称或函数调用。"""
        with self.assertRaisesRegex(ValueError, "必须是名称或函数调用"):
            _partition("equal + equal")

    def test_equal_groups_by_value_order_stable(self) -> None:
        """equal 按值归组并保留输入顺序。"""
        groups = Equal().split({"a": "x", "b": "y", "c": "x"})
        self.assertEqual(groups, (("a", "c"), ("b",)))

    def test_equal_accepts_integers(self) -> None:
        """equal 接受整数等可比较值。"""
        self.assertEqual(Equal().split({"a": 1, "b": 1}), (("a", "b"),))

    def test_edit_distance_groups_close_values(self) -> None:
        """编辑距离阈值内的值进入同一组。"""
        groups = EditDistance(1).split({"a": "Alpha", "b": "Alphb", "c": "Beta"})
        self.assertEqual(groups, (("a", "b"), ("c",)))

    def test_edit_distance_does_not_chain_merge(self) -> None:
        """贪心分组不会沿相似链把远端成员合并进来。"""
        groups = EditDistance(1).split({"a": "abc", "b": "abd", "c": "aed"})
        self.assertEqual(groups, (("a", "b"), ("c",)))

    def test_edit_distance_zero_requires_exact_match(self) -> None:
        """阈值为 0 时只合并完全相同的文本。"""
        self.assertEqual(
            EditDistance(0).split({"a": "x", "b": "x", "c": "y"}),
            (("a", "b"), ("c",)),
        )

    def test_edit_distance_validates_threshold(self) -> None:
        """阈值必须是非负整数。"""
        with self.assertRaisesRegex(TypeError, "必须是 int"):
            EditDistance("1")
        with self.assertRaisesRegex(ValueError, "不能为负数"):
            EditDistance(-1)

    def test_edit_distance_rejects_non_string_values(self) -> None:
        """编辑距离只接受文本。"""
        with self.assertRaisesRegex(TypeError, "必须是 str"):
            EditDistance(1).split({"a": 1})

    def test_all_keeps_common_relation(self) -> None:
        """all 只保留所有子划分共同认可的同组关系。"""
        partition = _partition("all(equal, edit_distance(1))")
        groups = partition.split({"a": "x", "b": "x", "c": "y"})
        self.assertEqual(groups, (("a", "b"), ("c",)))

    def test_any_merges_connected_relation(self) -> None:
        """any 合并任一子划分产生的连通关系。"""
        partition = _partition("any(equal, edit_distance(1))")
        groups = partition.split({"a": "x", "b": "x", "c": "y"})
        self.assertEqual(groups, (("a", "b", "c"),))

    def test_empty_composites_rejected_at_construction(self) -> None:
        """组合划分器至少需要一个子划分器。"""
        for composite in (All, Any):
            with (
                self.subTest(composite=composite),
                self.assertRaisesRegex(ValueError, "至少需要一个"),
            ):
                composite(())

    def test_equal_empty_mapping(self) -> None:
        """空映射划分结果为空。"""
        self.assertEqual(Equal().split({}), ())

    def test_edit_distance_equal_values_short_circuit(self) -> None:
        """完全相同的文本直接命中。"""
        self.assertEqual(
            EditDistance(1).split({"a": "x", "b": "x"}),
            (("a", "b"),),
        )


class GroupTest(unittest.TestCase):
    """验证分组词段先转换再划分。"""

    def test_default_partition_is_equal(self) -> None:
        """默认划分方式是 equal。"""
        self.assertEqual(Group(token="index").partition.text, "equal")

    def test_integer_conversion_makes_text_equal(self) -> None:
        """1 与 01 转换后进入同一组。"""
        compiled = _group(token="index=int")
        groups = compiled.split(
            {
                Path("a"): TokenValue("1", "1", ()),
                Path("b"): TokenValue("01", "01", ()),
            }
        )
        self.assertEqual(groups, ((Path("a"), Path("b")),))

    def test_key_transform_applies_before_partition(self) -> None:
        """分组键上的加工在划分前执行。"""
        compiled = _group(token="title:trim|lower")
        groups = compiled.split(
            {
                Path("a"): TokenValue(" A ", " A ", ()),
                Path("b"): TokenValue("a", "a", ()),
            }
        )
        self.assertEqual(groups, ((Path("a"), Path("b")),))

    def test_conversion_failure_propagates(self) -> None:
        """无法转换的值让该组失败。"""
        compiled = _group(token="index=int")
        with self.assertRaises(ValueError):
            compiled.split({Path("a"): TokenValue("x", "x", ())})

    def test_edit_distance_rejects_integer_key(self) -> None:
        """整数键不能搭配编辑距离划分器。"""
        compiled = _group(token="index=int", partition="edit_distance(1)")
        with self.assertRaisesRegex(TypeError, "必须是 str"):
            compiled.split({Path("a"): TokenValue("1", "1", ())})

    def test_ignore_token_rejected(self) -> None:
        """忽略词段不能作为分组键。"""
        with self.assertRaisesRegex(ValueError, "忽略词段只能用于 parse"):
            _group(token="_")

    def test_unknown_partition_rejected(self) -> None:
        """未知划分器在分组编译期失败。"""
        with self.assertRaisesRegex(ValueError, "未知划分器"):
            _group(token="index", partition="unknown")


if __name__ == "__main__":
    unittest.main()
