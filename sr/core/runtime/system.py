"""从文件运行状态读取系统字段。"""

from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import TYPE_CHECKING

from sr.core.contracts.system import SystemField, check_system_bindings
from sr.core.contracts.values import SystemValue
from sr.core.runtime.errors import PipelineError

if TYPE_CHECKING:
    from sr.core.runtime.state import FileState

_READERS: Mapping[SystemField, Callable[["FileState"], SystemValue | None]] = (
    MappingProxyType(
        {
            SystemField.FILE_PATH: lambda file: file.path,
            SystemField.FILE_NAME: lambda file: file.path.name,
            SystemField.FILE_STEM: lambda file: file.path.stem,
            SystemField.FILE_SUFFIX: lambda file: file.path.suffix.lower(),
            SystemField.FILE_PARENT: lambda file: file.path.parent,
            SystemField.FILE_PARENT_NAME: lambda file: file.path.parent.name,
            SystemField.GROUP_MEMBERS: lambda file: file.group,
            SystemField.RULE_NAME: lambda file: (
                file.rule.name if file.rule is not None else None
            ),
        }
    )
)


def read_system_field(field: SystemField, file: "FileState | None") -> SystemValue:
    """读取一个系统字段。

    Args:
        field: 待读取的字段声明。
        file: 已固定路径的文件运行状态。
    Returns:
        字段对应的路径、文本或组成员。
    Raises:
        PipelineError: 文件上下文缺失或字段尚未就绪。
    """
    if file is None or file.path is None:
        raise PipelineError("系统字段需要已固定路径的文件上下文")
    value = _READERS[field](file)
    if value is None or (field is SystemField.GROUP_MEMBERS and not value):
        raise PipelineError(f"系统字段 {field.value} 所需的文件信息尚未就绪")
    return value


def read_system_values(
    declaration: Mapping[str, SystemField], file: "FileState"
) -> Mapping[str, SystemValue]:
    """按声明读取一个文件的全部系统字段。

    Args:
        declaration: 端口到 SystemField 的映射。
        file: 当前调用使用的文件状态。
    Returns:
        端口到字段值的只读映射。
    Raises:
        PipelineError: 字段不可读或类型不符。
    """
    values = {}
    for port, field in check_system_bindings(declaration).items():
        value = read_system_field(field, file)
        if not field.accepts(value):
            raise PipelineError(
                f"系统输入 {port} 类型错误，需要 {field.value_type.__name__}"
            )
        values[port] = value
    return MappingProxyType(values)
