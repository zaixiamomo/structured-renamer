"""任务内的人工决策。"""

from dataclasses import dataclass

from sr.core.resolution.fact import Fact


@dataclass(frozen=True, slots=True)
class Answer:
    """一个文件字段的人工决策值。"""

    subject: str
    field: str
    value: str

    def __post_init__(self) -> None:
        """校验决策对象、字段和值。"""
        if not self.subject:
            raise ValueError("决策对象不能为空")
        if not self.field.isidentifier():
            raise ValueError(f"字段名必须是合法标识符：{self.field!r}")
        if not self.value:
            raise ValueError("决策值不能为空")

    def to_fact(self) -> Fact:
        """转换为核心可识别的人工事实。"""
        return Fact(
            subject=self.subject,
            field=self.field,
            value=self.value,
            source="human",
        )
