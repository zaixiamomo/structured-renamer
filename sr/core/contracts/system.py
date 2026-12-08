"""系统字段声明与绑定约束。"""

from collections.abc import Mapping
from enum import Enum
from pathlib import Path
from types import MappingProxyType

from sr.core.contracts.values import SystemValue


class SystemField(Enum):
    """可绑定到拓展端口的系统字段声明。"""

    FILE_PATH = "file.path"
    FILE_NAME = "file.name"
    FILE_STEM = "file.stem"
    FILE_SUFFIX = "file.suffix"
    FILE_PARENT = "file.parent"
    FILE_PARENT_NAME = "file.parent_name"
    GROUP_MEMBERS = "group.members"
    RULE_NAME = "rule.name"

    @property
    def value_type(self) -> type:
        """返回系统字段允许的值类型。"""
        if self in (SystemField.FILE_PATH, SystemField.FILE_PARENT):
            return Path
        if self is SystemField.GROUP_MEMBERS:
            return tuple
        return str

    def accepts(self, value: SystemValue) -> bool:
        """判断值是否符合字段声明的类型。"""
        if self is SystemField.GROUP_MEMBERS:
            return isinstance(value, tuple) and all(isinstance(p, Path) for p in value)
        return isinstance(value, self.value_type)


def check_system_bindings(
    declaration: Mapping[str, SystemField],
) -> Mapping[str, SystemField]:
    """校验并冻结端口到 SystemField 的映射。

    Args:
        declaration: 端口名到 SystemField 的映射。
    Returns:
        声明内容的只读副本。
    Raises:
        TypeError: 声明或字段来源类型不符。
        ValueError: 端口名不是合法标识符。
    """
    if not isinstance(declaration, Mapping):
        raise TypeError("system_bindings 必须是端口到 SystemField 的映射")
    for port, source in declaration.items():
        if not isinstance(port, str) or not port.isidentifier():
            raise ValueError("系统输入端口必须是合法标识符")
        if not isinstance(source, SystemField):
            raise TypeError("系统输入来源必须是 SystemField")
    return MappingProxyType(dict(declaration))
