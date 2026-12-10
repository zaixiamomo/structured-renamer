"""可以展示给调用者的应用错误。"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sr.application.batch import Batch


class ApplicationError(RuntimeError):
    """应用操作失败。"""


class UnfinishedBatchError(ApplicationError):
    """存在未完成批次，拒绝开始新的改名。"""

    def __init__(self, batch: "Batch") -> None:
        """保存未完成批次，供调用方展示和提示恢复命令。"""
        self.batch = batch
        super().__init__(f"目录 {batch.dir} 有未完成任务 {batch.short_id}")


class StateWriteError(ApplicationError):
    """状态写入失败或无法确定提交结果。"""


class RollbackError(ApplicationError):
    """操作失败且未能完整恢复，携带失败位置。"""

    def __init__(self, cause: BaseException, failures: tuple[str, ...]) -> None:
        """保存原始异常与未能恢复的具体位置。"""
        self.cause = cause
        self.failures = failures
        super().__init__(f"操作失败：{cause}；未能完整恢复：" + "；".join(failures))


class EngineError(Exception):
    """单个文件在引擎出口的错误，可携带阶段和原因类型。"""

    def __init__(
        self,
        message: str,
        *,
        stage: str | None = None,
        cause: BaseException | None = None,
    ) -> None:
        """保存错误消息、可选阶段和原始原因。"""
        self.stage = stage
        self.cause = cause
        super().__init__(message)
        if cause is not None:
            self.__cause__ = cause


class UnmatchedError(EngineError):
    """文件未匹配任何规则。"""


class StoredError(Exception):
    """从状态文件恢复的错误。"""

    def __init__(
        self,
        type_name: str,
        message: str,
        *,
        stage: str | None = None,
        cause_type: str | None = None,
    ) -> None:
        """保存原始异常类型名称、消息和可选的文件错误信息。"""
        self.type_name = type_name
        self.stage = stage
        self.cause_type = cause_type
        super().__init__(message)

    @classmethod
    def from_error(cls, error: Exception) -> "StoredError":
        """把任意执行错误归一为可序列化的状态错误。"""
        if isinstance(error, cls):
            return error
        stage = getattr(error, "stage", None)
        cause = getattr(error, "cause", None)
        return cls(
            type(error).__name__,
            str(error),
            stage=stage,
            cause_type=type(cause).__name__ if cause is not None else None,
        )
