"""把引擎观测转换为宿主改动；改名判决只在这里发生。"""

from pathlib import Path

from sr.application.change import Change
from sr.application.errors import ApplicationError, EngineError, UnmatchedError
from sr.application.protocols import FileSystem
from sr.model.evaluation import (
    Blocked,
    Evaluation,
    Failed,
    Produced,
    Skipped,
    Unmatched,
)
from sr.model.gap import Gap

# 这些字段的缺口由规则结构决定，人工补证无法解决。
_STRUCTURAL_FIELDS = ("parse", "render", "group")


def to_change(
    path: Path,
    evaluation: Evaluation,
    previous: Change | None,
    *,
    filesystem: FileSystem,
) -> Change:
    """把单文件观测转换为改动，并补上文件快照。"""
    target, error, gaps = _resolve(path, evaluation)
    stamp = None
    try:
        stamp = filesystem.stat(path)
    except (OSError, ValueError) as exc:
        stamp = previous.stamp if previous is not None else None
        if error is None:
            error = exc
    return Change(
        source=path,
        target=target,
        temporary=None,
        stamp=stamp,
        error=error,
        gaps=gaps,
    )


def require_all_planned(changes: tuple[Change, ...]) -> None:
    """拒绝包含不可补证成员的计划。"""
    for change in changes:
        if change.blocked:
            # 字段级缺口可以由人工决策补齐；规则结构缺口直接中止。
            if all(gap.field not in _STRUCTURAL_FIELDS for gap in change.gaps):
                continue
            status = "blocked"
        elif change.unmatched:
            status = "unmatched"
        elif change.failed:
            status = "failed"
        else:
            continue
        raise ApplicationError(
            f"新内核计划要求全部文件成功：{change.source} "
            f"[{status}] {change.error}；请检查规则或扫描目录后重新计划"
        )


def _resolve(
    path: Path,
    evaluation: Evaluation,
) -> tuple[Path | None, Exception | None, tuple[Gap, ...]]:
    """按观测变体给出目标、错误和缺口。"""
    match evaluation:
        case Produced(stem=stem, gaps=gaps):
            try:
                return path.with_name(stem + path.suffix), None, gaps
            except ValueError as exc:
                return None, exc, gaps
        case Blocked(gaps=gaps, message=message):
            return None, EngineError(message) if message else None, gaps
        case Unmatched(reason=reason, stage=stage):
            return None, UnmatchedError(reason or "未匹配任何规则", stage=stage), ()
        case Failed(message=message, stage=stage):
            return None, EngineError(message or "规则执行失败", stage=stage), ()
        case Skipped():
            return None, None, ()
    raise AssertionError(f"未处理的求值结果：{evaluation!r}")
