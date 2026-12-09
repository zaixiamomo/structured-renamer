"""字段来源策略声明。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator


class FieldPolicy(BaseModel):
    """一个字段允许与要求的来源。"""

    allowed: tuple[str, ...] = ()
    required: tuple[str, ...] = ()
    policy: Literal["consensus"] = "consensus"

    model_config = ConfigDict(frozen=True, extra="forbid")

    @model_validator(mode="after")
    def _check_sources(self) -> "FieldPolicy":
        """拒绝空来源名与非子集的必要来源。"""
        if any(not source for source in (*self.allowed, *self.required)):
            raise ValueError("来源名不能为空")
        if self.allowed and not set(self.required) <= set(self.allowed):
            raise ValueError("required 必须是 allowed 的子集")
        return self
