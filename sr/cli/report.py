"""把任务和历史格式化为文本或 JSON，不访问文件系统或输出流。"""

import json
import unicodedata
from pathlib import Path

from sr.application.answer import Answer
from sr.application.batch import Batch, BatchCounts
from sr.application.change import Change
from sr.application.errors import StoredError
from sr.application.ledger import HistoryEntry
from sr.core.resolution.gap import Gap

_STATUS_LABELS = {
    "planned": "待执行",
    "partial": "部分完成",
    "applied": "已完成",
    "undone": "已撤销",
    "running": "未完成",
}


def _paint(text: str, code: str, color: bool) -> str:
    """按需添加 ANSI 颜色，宽度计算始终使用原始文本。"""
    return f"\033[{code}m{text}\033[0m" if color else text


def _display_width(text: str) -> int:
    """按终端显示宽度计算文本列数。"""
    # 全角/宽字符占两列，组合标记和格式字符不占列。
    return sum(
        2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        for char in text
        if unicodedata.category(char) not in ("Mn", "Me", "Cf")
    )


def _arrow(backward: bool, color: bool) -> str:
    """返回与操作方向一致的灰色箭头。"""
    return _paint("<-" if backward else "->", "90", color)


def _format_move(
    source: str,
    target: str,
    width: int,
    color: bool,
    *,
    backward: bool,
    applied: bool,
) -> str:
    """对齐旧名后追加箭头和结果名，已执行结果标绿。"""
    padding = " " * (width - _display_width(source))
    if backward:
        return f"{_paint(source, '32', color)}{padding}  {_arrow(backward, color)}  {target}"
    return (
        f"{source}{padding}  {_arrow(backward, color)}  "
        f"{_paint(target, '32', color) if applied else target}"
    )


def _format_error(error: Exception) -> str:
    """显示错误类型和消息。"""
    type_name = (
        error.type_name if isinstance(error, StoredError) else type(error).__name__
    )
    return f"{type_name}: {error}"


def _format_counts(batch: Batch, *, color: bool) -> str:
    """汇总文件总数，并按状态输出非零项。"""
    counts = batch.counts()
    labeled = (
        ("成功", counts.applied, "32"),
        ("待执行", counts.pending, "36"),
        ("失败", counts.failed, "31"),
        ("阻断", counts.blocked, "33"),
        ("跳过", counts.skipped, "90"),
    )
    parts = [_paint(f"文件总数：{len(batch.changes)}", "34", color)]
    parts.extend(
        _paint(f"{label}：{value}", code, color)
        for label, value, code in labeled
        if value
    )
    return "  |  ".join(parts)


class _BatchTree:
    """按目录组织任务全部文件的文本树。"""

    def __init__(self, batch: Batch, *, color: bool) -> None:
        """按旧名建立目录和文件索引。"""
        self._batch = batch
        self._color = color
        self._files: dict[Path, Change] = {}
        self._children: dict[Path, set[Path]] = {batch.dir: set()}
        for change in batch.changes:
            source = change.source
            self._files[source] = change
            self._children.setdefault(source.parent, set()).add(source)
            parent = source.parent
            while parent != batch.dir:
                self._children.setdefault(parent.parent, set()).add(parent)
                parent = parent.parent

    def format(self) -> str:
        """返回根路径、目录分支和全部文件行。"""
        lines = [_paint(str(self._batch.dir), "1;34", self._color)]
        pending: list[tuple[Path | None, str]] = [(self._batch.dir, "")]
        while pending:
            directory, prefix = pending.pop()
            if directory is None:
                lines.append(prefix)
                continue
            children = sorted(
                self._children[directory],
                key=lambda path: (path in self._files, path.name),
            )
            width = max(
                (
                    _display_width(path.name)
                    for path in children
                    if path in self._files and not self._gray(self._files[path])
                ),
                default=0,
            )
            # 反向压栈让目录和文件都按展示顺序展开，避免递归深度限制。
            entries = []
            for index, path in enumerate(children):
                last = index == len(children) - 1
                branch = "└── " if last else "├── "
                continuation = "    " if last else "│   "
                if path in self._files:
                    label = self._format_file(path, width)
                else:
                    label = _paint(path.name + "/", "1;34", self._color)
                line = _paint(prefix + branch, "90", self._color) + label
                entries.append((path, line, prefix + continuation))
            for path, line, continuation in reversed(entries):
                if path not in self._files:
                    pending.append((path, continuation))
                pending.append((None, line))
        return "\n".join(lines)

    def _gray(self, change: Change) -> bool:
        """判断是否只显示灰色文件名。"""
        return change.unchanged

    def _format_gray(self, change: Change) -> str:
        """只显示灰色文件名。"""
        return _paint(change.source.name, "90", self._color)

    def _format_blocked(self, change: Change, width: int) -> str:
        """显示阻断原因与问题代码。"""
        codes = "、".join(dict.fromkeys(gap.code for gap in change.gaps))
        message = f"阻断：{codes}"
        if len(change.gaps) == 1:
            reason = change.gaps[0].reason
            if reason:
                message = f"{message}（{reason}）"
        else:
            details = "；".join(
                f"{gap.field}：{gap.reason}" for gap in change.gaps if gap.reason
            )
            if details:
                message = f"{message}（{details}）"
        padding = " " * (width - _display_width(change.source.name))
        arrow = _arrow(self._batch.direction == "backward", self._color)
        return f"{change.source.name}{padding}  {arrow}  {_paint(message, '33', self._color)}"

    def _format_file(self, path: Path, width: int) -> str:
        """在文件名同行追加改名、错误或阻断，保留未改名文件。"""
        change = self._files[path]
        if self._gray(change):
            return self._format_gray(change)
        backward = self._batch.direction == "backward"
        if change.blocked:
            return self._format_blocked(change, width)
        if change.error is not None:
            error = " ".join(_format_error(change.error).splitlines())
            padding = " " * (width - _display_width(path.name))
            message = _paint(error, "31", self._color)
            arrow = _arrow(backward, self._color)
            return f"{path.name}{padding}  {arrow}  {message}"
        if (change.applied or change.can_move) and change.target is not None:
            return _format_move(
                path.name,
                change.target.name,
                width,
                self._color,
                backward=backward,
                applied=change.applied,
            )
        return self._format_gray(change)


def format_batch(batch: Batch, *, color: bool = False) -> str:
    """把任务全部文件格式化为目录树，同行显示改名或错误。

    Args:
        batch: 待展示的任务；始终以旧名为起点，方向只决定箭头与高亮。
        color: 是否添加 ANSI 颜色。
    Returns:
        以任务目录为根、同目录内箭头对齐的文件树、决策和结果提示。
    """
    lines = [_BatchTree(batch, color=color).format(), ""]
    gaps = batch.gaps
    if gaps:
        counts: dict[str, int] = {}
        for gap in gaps:
            counts[gap.code] = counts.get(gap.code, 0) + 1
        labels = "、".join(f"{code}×{value}" for code, value in sorted(counts.items()))
        affected = {path for gap in gaps for path in gap.blocks}
        lines.append(
            _paint(
                f"阻断问题：{len(gaps)} 个（{labels}），影响 {len(affected)} 个文件",
                "33",
                color,
            )
        )
    answers = _format_answers(batch.answers, color=color)
    if answers:
        lines.extend(answers)
    lines.append(_format_counts(batch, color=color))
    lines.append(_format_hint(batch, color=color))
    return "\n".join(lines)


def _format_answers(answers: tuple[Answer, ...], *, color: bool) -> list[str]:
    """格式化任务级人工决策。"""
    if not answers:
        return []
    lines = [_paint("已决策：", "1;34", color)]
    lines.extend(
        f"  {answer.field}={answer.value} | {answer.subject}" for answer in answers
    )
    return lines


def _format_hint(batch: Batch, *, color: bool) -> str:
    """根据任务状态给出下一步命令。"""
    counts = batch.counts()
    if batch.status == "running":
        message = (
            f"任务执行中断；运行 sr undo {batch.short_id} 恢复旧名，"
            f"或 sr redo {batch.short_id} 继续新名"
        )
    elif batch.status == "undone":
        message = f"任务已撤销；运行 sr redo {batch.short_id} 重做"
    elif counts.blocked and counts.failed:
        message = (
            f"还有 {counts.blocked} 个文件待决策、{counts.failed} 个文件失败；"
            f"运行 sr edit {batch.short_id}"
        )
    elif counts.blocked:
        message = f"还有 {counts.blocked} 个文件待决策；运行 sr edit {batch.short_id}"
    elif counts.pending:
        message = f"运行 sr apply {batch.short_id} 执行剩余文件"
    elif counts.failed:
        message = "存在失败文件；检查规则或文件状态后重新 plan"
    elif batch.status == "applied":
        message = "任务已执行"
    elif not batch.changes or counts.applied == counts.pending == counts.failed == 0:
        message = "没有需要改名的文件"
    else:
        message = f"运行 sr show {batch.short_id} 查看详情"
    return _paint(message, "33", color)


def format_history(entries: tuple[HistoryEntry, ...], *, color: bool = False) -> str:
    """把任务历史格式化为单行摘要。

    Args:
        entries: 已按展示顺序排列的历史快照。
        color: 是否添加 ANSI 颜色。
    Returns:
        每个任务一行的状态、标识、时间和目录，字段以 | 分隔；无任务时返回提示。
    """
    lines = []
    for entry in entries:
        batch = entry.batch
        updated = batch.updated.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        if batch.status == "running":
            label, code = "未完成", "33"
        elif batch.status == "undone":
            label = "可重做" if entry.redoable else "已撤销"
            code = "36" if entry.redoable else "90"
        elif batch.status == "partial":
            label, code = "部分完成", "33"
        else:
            label, code = _STATUS_LABELS[batch.status], "32"
        status = _paint(label, code, color)
        lines.append(f"{status} | {batch.short_id} | {updated} | {batch.dir}")
    return "\n".join(lines) or _paint("没有任务记录", "33", color)


def format_unfinished(batch: Batch, *, color: bool = False) -> str:
    """格式化未完成任务的阻断提示。"""
    line = format_history((HistoryEntry(batch, False),), color=color)
    notice = _paint(
        "\n".join(
            (
                "检测到未完成的任务，已停止本次操作",
                "",
                f"查看详情：sr show {batch.short_id}",
                f"回滚旧名：sr undo {batch.short_id}",
                f"继续新名：sr redo {batch.short_id}",
            )
        ),
        "33",
        color,
    )
    return f"{line}\n{notice}"


def format_notice(message: str, *, color: bool = False) -> str:
    """把提示信息格式化为黄色文本。"""
    return _paint(message, "33", color)


def format_failure(message: str, *, color: bool = False) -> str:
    """把意外错误格式化为红色文本。"""
    return _paint(f"错误：{message}", "31", color)


def format_batch_json(batch: Batch) -> str:
    """把任务详情编码为 JSON 文本。"""
    return json.dumps(_batch_document(batch), ensure_ascii=False, indent=2)


def format_history_json(entries: tuple[HistoryEntry, ...]) -> str:
    """把任务摘要列表编码为 JSON 文本。"""
    document = [
        {
            **_batch_summary(entry.batch),
            "redoable": entry.redoable,
        }
        for entry in entries
    ]
    return json.dumps(document, ensure_ascii=False, indent=2)


def _batch_summary(batch: Batch) -> dict[str, object]:
    """把任务转换为不含成员明细的摘要。"""
    return {
        "id": batch.id,
        "short_id": batch.short_id,
        "dir": str(batch.dir),
        "direction": batch.direction,
        "status": batch.status,
        "updated": batch.updated.isoformat(),
        "counts": _counts_document(batch.counts()),
    }


def _batch_document(batch: Batch) -> dict[str, object]:
    """把任务转换为含成员明细的 JSON 对象。"""
    return {
        **_batch_summary(batch),
        "rule_path": None if batch.rule_path is None else str(batch.rule_path),
        "answers": [
            {
                "file": answer.subject,
                "field": answer.field,
                "value": answer.value,
            }
            for answer in batch.answers
        ],
        "gaps": [_gap_document(gap) for gap in batch.gaps],
        "changes": [
            {
                "source": str(change.source),
                "target": None if change.target is None else str(change.target),
                "applied": change.applied,
                "error": _error_document(change.error),
                "gaps": [_gap_document(gap) for gap in change.gaps],
            }
            for change in batch.changes
        ],
    }


def _counts_document(counts: BatchCounts) -> dict[str, int]:
    """把成员统计转换为 JSON 对象。"""
    return {
        "applied": counts.applied,
        "pending": counts.pending,
        "failed": counts.failed,
        "blocked": counts.blocked,
        "skipped": counts.skipped,
    }


def _gap_document(gap: Gap) -> dict[str, object]:
    """把未解决问题转换为 JSON 对象。"""
    return {
        "field": gap.field,
        "code": gap.code,
        "reason": gap.reason,
        "files": list(gap.blocks),
    }


def _error_document(error: Exception | None) -> dict[str, object] | None:
    """把异常转换为 JSON 对象。"""
    if error is None:
        return None
    type_name = (
        error.type_name if isinstance(error, StoredError) else type(error).__name__
    )
    return {"type": type_name, "message": str(error)}
