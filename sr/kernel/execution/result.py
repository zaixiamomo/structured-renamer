"""内核出口的逐文件结果。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from sr.kernel.resolution.gap import Gap
from sr.kernel.rule.rule import CompiledRule
from sr.kernel.trace import Trace


class FileStatus(str, Enum):
    """单文件在内核出口的状态。"""

    PLANNED = "planned"
    UNMATCHED = "unmatched"
    BLOCKED = "blocked"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class FileOutcome:
    """一个文件的最终内核结果。"""

    path: Path
    status: FileStatus
    body: str | None = None
    fields: Mapping[str, object] = field(default_factory=dict)
    gaps: tuple[Gap, ...] = ()
    error: str = ""
    trace: Trace | None = None


@dataclass(frozen=True, slots=True)
class RunResult:
    """一次内核运行的完整输出。"""

    rule: CompiledRule
    files: Mapping[Path, FileOutcome] = field(default_factory=dict)
    trace: Trace | None = None
