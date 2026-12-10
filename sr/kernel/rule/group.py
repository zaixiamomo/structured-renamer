"""group 阶段：按 parse 捕获建立分组。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from sr.kernel.rule.partition import PartitionCompiler, Partitioner
from sr.kernel.rule.transform import TransformCompiled, TransformCompiler


@dataclass(frozen=True, slots=True)
class GroupSpec:
    """一条分组声明。

    当前分组只读取 parse 捕获；后续如果允许消费插件输出，需要显式
    提升分组阶段在字段图中的位置，不能隐式改变阶段顺序。
    """

    token: str
    partitioner: str = "equal"


@dataclass(frozen=True, slots=True)
class CompiledGroupEntry:
    """一个分组词段与划分器。"""

    declaration: GroupSpec
    name: str
    qualifier: str | None
    transform: TransformCompiled
    partitioner: Partitioner

    def split(
        self,
        values: Mapping[Path, object],
    ) -> tuple[tuple[Path, ...], ...]:
        """按转换后的捕获值划分成员。"""
        converted: dict[Path, object] = {}
        for path, value in values.items():
            text = self.transform.clean(str(value))
            converted[path] = int(text) if self.qualifier == "int" else text
        return self.partitioner.split(converted)


@dataclass(frozen=True, slots=True)
class CompiledGroup:
    """编译后的分组声明集合。"""

    entries: tuple[CompiledGroupEntry, ...] = ()


class GroupCompiler:
    """把分组声明编译为可执行的分组计划。"""

    def __init__(self) -> None:
        self._transforms = TransformCompiler()
        self._partitions = PartitionCompiler()

    def compile(self, groups: tuple[GroupSpec, ...]) -> CompiledGroup:
        """编译分组词段、转换器和划分器。"""
        compiled: list[CompiledGroupEntry] = []
        for group in groups:
            declaration, _, transform = group.token.partition(":")
            name, separator, qualifier = declaration.partition("=")
            name = name.strip()
            if not name.isidentifier():
                raise ValueError(f"非法分组词段：{group.token!r}")
            if qualifier and qualifier != "int":
                raise ValueError(f"未知分组限定符：{qualifier!r}")
            compiled.append(
                CompiledGroupEntry(
                    declaration=group,
                    name=name,
                    qualifier=qualifier if separator else None,
                    transform=self._transforms.compile(transform),
                    partitioner=self._partitions.compile(group.partitioner),
                )
            )
        return CompiledGroup(tuple(compiled))
