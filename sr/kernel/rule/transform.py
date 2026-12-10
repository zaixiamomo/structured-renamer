"""字段与模板使用的清洗链 DSL。"""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

Cleaner = Callable[[str], str]

# 只放行常见 strftime/strptime 指令，避免平台差异和意外格式。
_DIRECTIVES = frozenset("aAbBcdHIjmMpSUwWxXyYfzZGVu%")


@dataclass(frozen=True, slots=True)
class TransformCompiled:
    """按顺序执行的清洗步骤。"""

    text: str
    steps: tuple[Cleaner, ...] = ()

    def clean(self, text: str) -> str:
        """依次应用清洗步骤；空链返回原文。"""
        if type(text) is not str:
            raise TypeError("清洗输入必须是 str")
        for step in self.steps:
            text = step(text)
            if type(text) is not str:
                raise TypeError("清洗输出必须是 str")
        return text


class TransformCompiler:
    """把 ``trim | lower | replace(...)`` 编译为清洗步骤。"""

    def compile(self, text: str) -> TransformCompiled:
        """解析清洗链；空文本表示不使用清洗。"""
        source = text.strip()
        if not source:
            return TransformCompiled(text)
        expression = ast.parse(source, mode="eval").body
        steps: list[Cleaner] = []
        pending = [expression]
        while pending:
            node = pending.pop()
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
                pending.extend((node.right, node.left))
                continue
            steps.append(self._compile_step(node))
        return TransformCompiled(text, tuple(steps))

    def _compile_step(self, node: ast.expr) -> Cleaner:
        """把单个名称或常量调用编译为清洗函数。"""
        if isinstance(node, ast.Name):
            name = node.id
            arguments: tuple[object, ...] = ()
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and not node.keywords
            and all(isinstance(arg, ast.Constant) for arg in node.args)
        ):
            name = node.func.id
            arguments = tuple(arg.value for arg in node.args)
        else:
            raise ValueError("清洗步骤必须是名称或仅含常量位置参数的调用")

        if name == "trim" and not arguments:
            return str.strip
        if name == "lower" and not arguments:
            return str.lower
        if name == "upper" and not arguments:
            return str.upper
        if name == "capitalize" and not arguments:
            return str.capitalize
        if name == "replace" and len(arguments) == 2:
            old, new = arguments
            if not isinstance(old, str) or not isinstance(new, str):
                raise ValueError("replace 的两个参数必须是字符串")
            return lambda text, old=old, new=new: text.replace(old, new)
        if name == "zpad" and len(arguments) == 1:
            width = arguments[0]
            if type(width) is not int or width < 0 or width > 10000:
                raise ValueError("zpad 宽度必须是 0 到 10000 之间的整数")
            return lambda text, width=width: text.zfill(width)
        if name == "date_format" and len(arguments) == 2:
            input_format, output_format = arguments
            _check_date_format(input_format, output_format)
            return lambda text, source=input_format, target=output_format: (
                datetime.strptime(text, source).strftime(target)
            )
        raise ValueError(f"未知或参数不匹配的清洗步骤：{name}")


def _check_date_format(input_format: object, output_format: object) -> None:
    """校验日期格式和允许的 strftime 指令。"""
    for value in (input_format, output_format):
        if type(value) is not str:
            raise TypeError("date_format 的输入和输出格式必须是字符串")
        if not value.strip():
            raise ValueError("date_format 的输入和输出格式不能为空")
        position = 0
        while position < len(value):
            if value[position] == "%":
                position += 1
                if position == len(value) or value[position] not in _DIRECTIVES:
                    raise ValueError(f"date_format 不支持的格式指令：{value!r}")
            position += 1
