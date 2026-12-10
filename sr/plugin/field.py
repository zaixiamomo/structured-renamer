"""公共字段的值类型。"""

from enum import Enum


class FieldType(str, Enum):
    """公共字段的值类型。"""

    TEXT = "text"
    INTEGER = "integer"
    PATH = "path"
    PATHS = "paths"
