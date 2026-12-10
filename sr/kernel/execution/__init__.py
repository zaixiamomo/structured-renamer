"""逐文件执行、阶段管线与内核入口。"""

from sr.kernel.execution.assembly import assemble_engine, assemble_pipeline
from sr.kernel.execution.context import ExecutionContext
from sr.kernel.execution.engine import Engine, RunRequest
from sr.kernel.execution.pipeline import Pipeline, Stage
from sr.kernel.execution.result import FileOutcome, FileStatus, RunResult

__all__ = [
    "Engine",
    "ExecutionContext",
    "FileOutcome",
    "FileStatus",
    "Pipeline",
    "RunRequest",
    "RunResult",
    "Stage",
    "assemble_engine",
    "assemble_pipeline",
]
