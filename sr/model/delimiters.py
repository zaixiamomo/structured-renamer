"""模板定界符的共享值对象。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Delimiters:
    """全局模板定界符。"""

    open: str
    close: str

    def __post_init__(self) -> None:
        """校验定界符是不同且非保留的单字符。

        Raises:
            TypeError: 定界符不是字符串。
            ValueError: 定界符为空、不是单个字符、相同或使用保留字符。
        """
        if type(self.open) is not str or type(self.close) is not str:
            raise TypeError("模板定界符必须是字符串")
        if len(self.open) != 1 or len(self.close) != 1:
            raise ValueError("模板定界符必须是单个字符")
        if self.open == self.close:
            raise ValueError("模板定界符不能相同")
        if self.open in "/\\" or self.close in "/\\":
            raise ValueError("模板定界符不能使用保留字符 / 或 \\")
