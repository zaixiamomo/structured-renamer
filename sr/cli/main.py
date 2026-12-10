"""命令行参数、子命令分发与退出码。"""

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from sr.application.answer import Answer
from sr.application.batch import Batch, TaskStatus
from sr.application.errors import ApplicationError, UnfinishedBatchError
from sr.cli.editor import EditorError, edit_text
from sr.cli.parser import build_parser
from sr.cli.sheet import SheetError, format_sheet, parse_sheet

if TYPE_CHECKING:
    from sr.application.service import RenameService


def _write(text: str, stream: TextIO) -> None:
    """按输出流编码安全写出单行文本。"""
    if not text:
        return
    encoding = getattr(stream, "encoding", None)
    if encoding:
        text = text.encode(encoding, errors="backslashreplace").decode(encoding)
    stream.write(text + "\n")


def _use_color(stream: TextIO) -> bool:
    """按终端能力决定是否启用颜色。"""
    if not stream.isatty() or os.environ.get("TERM") == "dumb":
        return False
    if os.name != "nt":
        return True
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetConsoleMode.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel.GetConsoleMode.restype = wintypes.BOOL
    kernel.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.SetConsoleMode.restype = wintypes.BOOL
    handle = msvcrt.get_osfhandle(stream.fileno())
    flags = wintypes.DWORD()
    return kernel.GetConsoleMode(handle, ctypes.byref(flags)) and kernel.SetConsoleMode(
        handle, flags.value | 0x0004
    )


def _task_exit_code(batch: Batch) -> int:
    """按任务状态、失败和阻断数量返回结果码。"""
    if batch.status == "running":
        return 1
    counts = batch.counts()
    if counts.failed:
        return 1
    if counts.blocked:
        return 3
    return 0


def _undo_exit_code(batch: Batch) -> int:
    """撤销完成后只把失败视为错误。"""
    if batch.status == "running" or batch.counts().failed:
        return 1
    return 0


def _pick_task(
    service: "RenameService",
    directory: Path,
    statuses: tuple[TaskStatus, ...] | None = None,
    *,
    redoable: bool = False,
) -> str | None:
    """按当前目录和状态选择最新任务标识。"""
    for entry in service.history(directory):
        if statuses is not None and entry.batch.status not in statuses:
            continue
        if redoable and not entry.redoable:
            continue
        return entry.batch.id
    return None


def _require_task(
    service: "RenameService",
    batch_id: str | None,
    statuses: tuple[TaskStatus, ...] | None,
    *,
    redoable: bool = False,
) -> str:
    """返回显式标识，或当前目录中最新匹配任务。"""
    if batch_id is not None:
        return batch_id
    found = _pick_task(service, Path.cwd(), statuses, redoable=redoable)
    if found is None:
        raise ApplicationError("当前目录没有可用任务")
    return found


def _run_plan(
    *,
    service: "RenameService",
    args: argparse.Namespace,
    color: bool,
) -> int:
    """创建任务并输出计划。"""
    from sr.cli.report import format_batch, format_batch_json

    batch = service.plan(args.dir, args.rule)
    output = format_batch_json(batch) if args.json else format_batch(batch, color=color)
    _write(output, sys.stdout)
    return _task_exit_code(batch)


def _read_stdin_text() -> str:
    """按 UTF-8 读取标准输入，兼容 BOM。"""
    try:
        return sys.stdin.buffer.read().decode("utf-8-sig")
    except AttributeError:
        return sys.stdin.read()
    except UnicodeDecodeError as exc:
        raise ApplicationError("标准输入必须是 UTF-8 文本") from exc


def _collect_answers(
    *,
    batch: Batch,
    print_sheet: bool,
    read_stdin: bool,
    notice_color: bool,
) -> tuple[Answer, ...] | None:
    """打印、读取或编辑任务决策表。"""
    from sr.cli.report import format_notice

    if print_sheet:
        _write(format_sheet(batch), sys.stdout)
        return None
    if read_stdin:
        try:
            return parse_sheet(_read_stdin_text(), batch)
        except SheetError as exc:
            raise ApplicationError(str(exc)) from exc

    text = format_sheet(batch)
    for _attempt in range(3):
        try:
            edited = edit_text(text)
        except EditorError as exc:
            raise ApplicationError(str(exc)) from exc
        try:
            return parse_sheet(edited, batch)
        except SheetError as exc:
            _write(
                format_notice(f"决策表有错误：{exc}", color=notice_color),
                sys.stderr,
            )
            text = f"# 上次保存有错误：{exc}\n{edited}"
    raise ApplicationError("决策表多次保存无效，已取消")


def _run_edit(
    *,
    service: "RenameService",
    args: argparse.Namespace,
    color: bool,
    notice_color: bool,
) -> int:
    """编辑任务决策并重新计划未执行成员。"""
    from sr.cli.report import format_batch, format_batch_json

    task_id = _require_task(
        service,
        args.batch_id,
        ("planned", "partial"),
    )
    batch = service.find_batch(task_id)
    if batch.rule_engine != service.engine_name:
        from sr.bootstrap import service_for

        service = service_for(batch.rule_engine)
    answers = _collect_answers(
        batch=batch,
        print_sheet=args.print_sheet,
        read_stdin=args.read_stdin,
        notice_color=notice_color,
    )
    if answers is None:
        return 0
    updated = service.edit(task_id, answers)
    output = (
        format_batch_json(updated) if args.json else format_batch(updated, color=color)
    )
    _write(output, sys.stdout)
    return 0


def _run_apply(
    *,
    service: "RenameService",
    args: argparse.Namespace,
    color: bool,
) -> int:
    """执行任务中当前可执行成员。"""
    from sr.cli.report import format_batch, format_batch_json

    task_id = _require_task(
        service,
        args.batch_id,
        ("planned", "partial", "running"),
    )
    batch = service.apply(task_id)
    output = format_batch_json(batch) if args.json else format_batch(batch, color=color)
    _write(output, sys.stdout)
    return _task_exit_code(batch)


def _run_undo(
    *,
    service: "RenameService",
    args: argparse.Namespace,
    color: bool,
) -> int:
    """撤销任务中已执行文件。"""
    from sr.cli.report import format_batch

    task_id = _require_task(
        service,
        args.batch_id,
        ("applied", "partial", "running"),
    )
    batch = service.undo(task_id)
    _write(format_batch(batch, color=color), sys.stdout)
    return _undo_exit_code(batch)


def _run_redo(
    *,
    service: "RenameService",
    args: argparse.Namespace,
    color: bool,
) -> int:
    """重做已撤销任务或继续中断任务。"""
    from sr.cli.report import format_batch

    task_id = args.batch_id
    if task_id is None:
        task_id = _pick_task(service, Path.cwd(), ("running",))
    if task_id is None:
        task_id = _pick_task(service, Path.cwd(), redoable=True)
    if task_id is None:
        raise ApplicationError("当前目录没有可重做的任务")
    batch = service.redo(task_id)
    _write(format_batch(batch, color=color), sys.stdout)
    return _task_exit_code(batch)


def _run_list(
    *,
    service: "RenameService",
    args: argparse.Namespace,
    color: bool,
) -> int:
    """列出任务历史。"""
    from sr.cli.report import format_history, format_history_json

    entries = service.history(args.dir)
    output = (
        format_history_json(entries)
        if args.json
        else format_history(entries, color=color)
    )
    _write(output, sys.stdout)
    return 0


def _run_show(
    *,
    service: "RenameService",
    args: argparse.Namespace,
    color: bool,
) -> int:
    """查看任务详情。"""
    from sr.cli.report import format_batch, format_batch_json

    task_id = _require_task(service, args.batch_id, None)
    batch = service.find_batch(task_id)
    output = format_batch_json(batch) if args.json else format_batch(batch, color=color)
    _write(output, sys.stdout)
    return _task_exit_code(batch) if args.check else 0


def _run_discard(
    *,
    service: "RenameService",
    args: argparse.Namespace,
) -> int:
    """丢弃尚未执行的任务。"""
    task_id = _require_task(
        service,
        args.batch_id,
        ("planned", "undone"),
    )
    batch = service.discard(task_id)
    _write(f"已丢弃任务 {batch.short_id}", sys.stdout)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """执行一次 CLI 调用。

    Args:
        argv: 参数列表；省略时读取 sys.argv。
    Returns:
        退出码：0 成功，1 失败，2 参数错误，3 仍有待决策，130 安全取消。
    Raises:
        SystemExit: argparse 处理帮助、版本或无效参数时退出。
    """
    args = build_parser().parse_args(argv)
    notice_color = _use_color(sys.stderr) and not args.no_color
    try:
        # 帮助与版本不加载插件、适配器和运行服务。
        from sr.bootstrap import assemble_application
        from sr.cli.report import format_failure, format_notice, format_unfinished
        from sr.configuration import Configuration

        color = _use_color(sys.stdout) and not args.no_color
        engine = "legacy" if getattr(args, "legacy", False) else "kernel"
        service = assemble_application(Configuration(engine=engine))
        if args.command == "plan":
            return _run_plan(service=service, args=args, color=color)
        if args.command == "edit":
            return _run_edit(
                service=service,
                args=args,
                color=color,
                notice_color=notice_color,
            )
        if args.command == "apply":
            return _run_apply(service=service, args=args, color=color)
        if args.command == "undo":
            return _run_undo(service=service, args=args, color=color)
        if args.command == "redo":
            return _run_redo(service=service, args=args, color=color)
        if args.command == "list":
            return _run_list(service=service, args=args, color=color)
        if args.command == "show":
            return _run_show(service=service, args=args, color=color)
        return _run_discard(service=service, args=args)
    except KeyboardInterrupt:
        # 若已写入 running 任务，下一次 undo 或 redo 可继续恢复。
        _write(format_notice("已中断", color=notice_color), sys.stderr)
        return 130
    except UnfinishedBatchError as exc:
        _write(format_unfinished(exc.batch, color=notice_color), sys.stderr)
        return 1
    except ApplicationError as exc:
        _write(format_notice(str(exc), color=notice_color), sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - CLI 边界统一报告运行错误
        _write(format_failure(str(exc), color=notice_color), sys.stderr)
        return 1
