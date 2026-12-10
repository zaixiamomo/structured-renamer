"""parse / render 条件表达式 DSL。"""

from __future__ import annotations

import ast
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

Fields = Mapping[str, object]
Predicate = Callable[[Fields, "FileInfo | None"], bool]
Reader = Callable[[Fields, "FileInfo | None"], object]


@dataclass(frozen=True, slots=True)
class FileInfo:
    """条件表达式可读取的文件系统字段。"""

    path: Path

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def stem(self) -> str:
        return self.path.stem

    @property
    def suffix(self) -> str:
        return self.path.suffix.lower()

    @property
    def parent(self) -> Path:
        return self.path.parent

    @property
    def parent_name(self) -> str:
        return self.path.parent.name


@dataclass(frozen=True, slots=True)
class ConditionCompiled:
    """已编译的布尔条件。

    `references` 是条件读取的全部字段；`exists_references` 是只用于
    `exists(...)` 存在性判断的字段。后者可以按可选需求解析，字段缺失
    不会单独阻断文件。
    """

    text: str
    predicate: Predicate
    references: frozenset[str] = frozenset()
    exists_references: frozenset[str] = frozenset()

    def evaluate(self, fields: Fields, *, file: FileInfo | None = None) -> bool:
        """在字段和文件上下文上求值。"""
        return self.predicate(fields, file)


class ConditionCompiler:
    """把单行条件表达式编译为谓词。"""

    def compile(self, text: str) -> ConditionCompiled:
        """编译条件；空文本表示恒真。"""
        source = text.strip()
        if not source:
            return ConditionCompiled(text, lambda fields, file: True)
        if len(source.splitlines()) != 1:
            raise ValueError("条件必须是非空单行表达式")
        tree = ast.parse(source, mode="eval")
        references: set[str] = set()
        exists_references: set[str] = set()
        predicate = self._compile_condition(
            tree.body,
            references,
            exists_references,
        )
        return ConditionCompiled(
            text,
            predicate,
            frozenset(references),
            frozenset(exists_references),
        )

    def _compile_condition(
        self,
        node: ast.expr,
        references: set[str],
        exists_references: set[str],
    ) -> Predicate:
        """递归编译布尔、比较和 exists 表达式。"""
        if isinstance(node, ast.BoolOp):
            predicates = tuple(
                self._compile_condition(value, references, exists_references)
                for value in node.values
            )
            if isinstance(node.op, ast.And):
                return lambda fields, file: all(
                    predicate(fields, file) for predicate in predicates
                )
            if isinstance(node.op, ast.Or):
                return lambda fields, file: any(
                    predicate(fields, file) for predicate in predicates
                )
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            predicate = self._compile_condition(
                node.operand,
                references,
                exists_references,
            )
            return lambda fields, file: not predicate(fields, file)
        if isinstance(node, ast.Compare):
            return self._compile_compare(node, references)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "exists"
            and len(node.args) == 1
            and not node.keywords
        ):
            argument = node.args[0]
            if isinstance(argument, ast.Name):
                name = argument.id
                if name != "file":
                    references.add(name)
                    exists_references.add(name)
                return lambda fields, file: name in fields
            if self._is_file_attribute(argument):
                attribute = argument.attr  # type: ignore[attr-defined]
                return lambda fields, file: getattr(file, attribute, None) is not None
        raise ValueError("不支持的条件表达式")

    def _compile_compare(self, node: ast.Compare, references: set[str]) -> Predicate:
        """编译单次 Eq / NotEq / In / NotIn 比较。"""
        if len(node.ops) != 1:
            raise ValueError("不支持连续比较")
        left = self._compile_value(node.left, references)
        right = self._compile_value(node.comparators[0], references)
        operator = node.ops[0]
        if isinstance(operator, ast.Eq):
            return lambda fields, file: left(fields, file) == right(fields, file)
        if isinstance(operator, ast.NotEq):
            return lambda fields, file: left(fields, file) != right(fields, file)
        if isinstance(operator, ast.In):
            return lambda fields, file: left(fields, file) in right(fields, file)
        if isinstance(operator, ast.NotIn):
            return lambda fields, file: left(fields, file) not in right(fields, file)
        raise ValueError("不支持的比较运算")

    def _compile_value(self, node: ast.expr, references: set[str]) -> Reader:
        """编译字段引用、文件属性、字符串常量和字符串列表。"""
        if isinstance(node, ast.Name):
            if node.id == "file":
                raise ValueError("file 必须配合具体属性使用")
            references.add(node.id)
            return lambda fields, file: fields[node.id]
        if self._is_file_attribute(node):
            attribute = node.attr  # type: ignore[attr-defined]
            return lambda fields, file: str(getattr(file, attribute, None))
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            value = node.value
            return lambda fields, file: value
        if isinstance(node, ast.List):
            if not all(
                isinstance(item, ast.Constant) and isinstance(item.value, str)
                for item in node.elts
            ):
                raise ValueError("候选列表只能包含字符串")
            values = tuple(item.value for item in node.elts)  # type: ignore[attr-defined]
            return lambda fields, file: values
        raise ValueError("只支持字段、file.*、字符串和字符串列表")

    @staticmethod
    def _is_file_attribute(node: ast.expr) -> bool:
        """判断节点是否为 file.attr。"""
        return (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "file"
            and node.attr in {"name", "stem", "suffix", "path", "parent", "parent_name"}
        )
