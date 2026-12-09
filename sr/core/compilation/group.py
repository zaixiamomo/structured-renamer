"""分组声明与编译。"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from sr.core.compilation.partition import (
    Partition,
    PartitionCompiled,
    PartitionCompiler,
)
from sr.core.compilation.token import Token, TokenCompiled, TokenCompiler
from sr.core.contracts.values import TokenValue


class Group(BaseModel):
    """选择分组词段与划分器的声明。"""

    token: Token
    partition: Partition = Field(default_factory=lambda: Partition("equal"))

    model_config = ConfigDict(frozen=True, extra="forbid")

    @field_validator("partition", mode="before")
    @classmethod
    def _parse_partition(cls, value: object) -> object:
        """允许用字符串简写划分器。"""
        return Partition(value) if isinstance(value, str) else value


@dataclass(frozen=True)
class GroupCompiled:
    """按词段转换值划分组员的编译产物。"""

    token: TokenCompiled
    partition: PartitionCompiled

    def split(self, values: Mapping[Path, TokenValue]) -> tuple[tuple[Path, ...], ...]:
        """按转换后的字段值划分成员。

        Args:
            values: 成员路径到捕获值的映射。
        Returns:
            若干成员路径元组。
        Raises:
            ValueError: 字段值无法转换。
        """
        converted = {
            path: self.token.apply(value.value, convert=True)
            for path, value in values.items()
        }
        return self.partition.split(converted)


class GroupCompiler:
    """编译分组词段和划分器。"""

    def __init__(self) -> None:
        """创建分组 DSL 所需的子编译器。"""
        self._tokens = TokenCompiler()
        self._partitions = PartitionCompiler()

    def compile(self, declaration: Group) -> GroupCompiled:
        """编译分组声明。

        Args:
            declaration: 分组声明。
        Returns:
            包含转换用词段和已编译划分器的产物。
        Raises:
            ValueError: 词段或划分器编译失败。
        """
        return GroupCompiled(
            token=self._tokens.compile(declaration.token, "convert"),
            partition=self._partitions.compile(declaration.partition),
        )
