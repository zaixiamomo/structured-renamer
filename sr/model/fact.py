"""带出处的字段事实。"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Fact:
    """一条不可变、带出处的来源断言。"""

    subject: str
    field: str
    value: object
    source: str

    def __post_init__(self) -> None:
        """校验事实字段非空。"""
        if not self.subject or not self.field or not self.source:
            raise ValueError("事实的 subject、field 与 source 不能为空")
