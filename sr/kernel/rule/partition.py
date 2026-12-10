"""分组成员值的划分器与表达式编译。"""

from __future__ import annotations

import ast
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class Partitioner(Protocol):
    """把文件到值的映射划分为若干组。"""

    def split(
        self,
        values: Mapping[Path, object],
    ) -> tuple[tuple[Path, ...], ...]:
        """按具体策略划分成员。"""
        ...


class Equal:
    """按值相等划分成组。"""

    def split(
        self,
        values: Mapping[Path, object],
    ) -> tuple[tuple[Path, ...], ...]:
        """按与组首成员值相等归组。"""
        groups: list[list[Path]] = []
        for member, value in values.items():
            for group in groups:
                if value == values[group[0]]:
                    group.append(member)
                    break
            else:
                groups.append([member])
        return tuple(tuple(group) for group in groups)


class All:
    """要求所有子划分器都把成员划为同组。"""

    def __init__(self, partitioners: tuple[Partitioner, ...]) -> None:
        """保存子划分器，至少一个。"""
        if not partitioners:
            raise ValueError("all 至少需要一个子划分器")
        self._partitioners = partitioners

    def split(
        self,
        values: Mapping[Path, object],
    ) -> tuple[tuple[Path, ...], ...]:
        """按各子划分的组号组合签名合并。"""
        memberships = [
            {
                key: index
                for index, group in enumerate(partitioner.split(values))
                for key in group
            }
            for partitioner in self._partitioners
        ]
        groups: dict[tuple[int, ...], list[Path]] = {}
        for key in values:
            signature = tuple(membership[key] for membership in memberships)
            groups.setdefault(signature, []).append(key)
        return tuple(tuple(group) for group in groups.values())


class Any:
    """任意子划分器连通的成员合并为一组。"""

    def __init__(self, partitioners: tuple[Partitioner, ...]) -> None:
        """保存子划分器，至少一个。"""
        if not partitioners:
            raise ValueError("any 至少需要一个子划分器")
        self._partitioners = partitioners

    def split(
        self,
        values: Mapping[Path, object],
    ) -> tuple[tuple[Path, ...], ...]:
        """用并查集合并子划分产生的连通分量。"""
        parents = {key: key for key in values}

        def find(key: Path) -> Path:
            """查找并压缩并查集根节点。"""
            while parents[key] != key:
                parents[key] = parents[parents[key]]
                key = parents[key]
            return key

        for partitioner in self._partitioners:
            for group in partitioner.split(values):
                root = find(group[0])
                for key in group[1:]:
                    parents[find(key)] = root

        groups: dict[Path, list[Path]] = {}
        for key in values:
            groups.setdefault(find(key), []).append(key)
        return tuple(tuple(group) for group in groups.values())


@dataclass(frozen=True, slots=True)
class EditDistance:
    """按最大编辑距离贪心聚类的划分器。"""

    max_distance: int

    def __post_init__(self) -> None:
        """校验阈值。"""
        if type(self.max_distance) is not int:
            raise TypeError("编辑距离阈值必须是 int")
        if self.max_distance < 0:
            raise ValueError("编辑距离阈值不能为负数")

    def split(
        self,
        values: Mapping[Path, object],
    ) -> tuple[tuple[Path, ...], ...]:
        """按输入顺序贪心成组。"""
        if any(type(value) is not str for value in values.values()):
            raise TypeError("编辑距离输入必须是 str")
        groups: list[list[Path]] = []
        for member, value in values.items():
            for group in groups:
                if all(
                    self._within_distance(str(value), str(values[peer]))
                    for peer in group
                ):
                    group.append(member)
                    break
            else:
                groups.append([member])
        return tuple(tuple(group) for group in groups)

    def _within_distance(self, left: str, right: str) -> bool:
        """用滚动一行动态规划判断距离是否不超过阈值。"""
        if abs(len(left) - len(right)) > self.max_distance:
            return False
        if left == right:
            return True
        if len(left) < len(right):
            left, right = right, left
        previous = list(range(len(right) + 1))
        for row, left_char in enumerate(left, start=1):
            current = [row]
            for column, right_char in enumerate(right, start=1):
                current.append(
                    min(
                        previous[column] + 1,
                        current[column - 1] + 1,
                        previous[column - 1] + (left_char != right_char),
                    )
                )
            previous = current
        return previous[-1] <= self.max_distance


class PartitionCompiler:
    """把 ``equal``/``all``/``any``/``edit_distance`` 表达式编译为划分器。"""

    def compile(self, text: str) -> Partitioner:
        """解析表达式并返回可执行划分器。"""
        source = text.strip()
        if not source:
            raise ValueError("分组划分器不能为空")
        expression = ast.parse(source, mode="eval").body
        return self._compile(expression)

    def _compile(self, expression: ast.expr) -> Partitioner:
        """递归编译名称或调用形式的划分器。"""
        if isinstance(expression, ast.Name):
            name = expression.id
            arguments: tuple[ast.expr, ...] = ()
        elif (
            isinstance(expression, ast.Call)
            and isinstance(expression.func, ast.Name)
            and not expression.keywords
        ):
            name = expression.func.id
            arguments = tuple(expression.args)
        else:
            raise ValueError("划分表达式必须是名称或函数调用")
        if name in {"any", "all"}:
            if not arguments:
                raise ValueError(f"{name} 至少需要一个子划分器")
            children = tuple(self._compile(argument) for argument in arguments)
            return Any(children) if name == "any" else All(children)
        if name == "equal":
            if arguments:
                raise ValueError("equal 不接受参数")
            return Equal()
        if name == "edit_distance":
            if len(arguments) != 1:
                raise ValueError("edit_distance 需要一个整数参数")
            value = self._argument(arguments[0])
            return EditDistance(value)
        raise ValueError(f"未知划分器：{name}")

    @staticmethod
    def _argument(expression: ast.expr) -> object:
        """只接受 Python 字面量参数。"""
        if isinstance(expression, ast.Constant):
            return expression.value
        raise ValueError("划分器参数必须是字面量")
