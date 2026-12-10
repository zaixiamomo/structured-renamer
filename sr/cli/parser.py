import argparse
from pathlib import Path

from sr import __version__


def build_parser() -> argparse.ArgumentParser:
    """构造 plan、edit、apply、undo、redo、list、show、discard 子命令。"""
    parser = argparse.ArgumentParser(
        prog="sr",
        allow_abbrev=False,
        description="使用 YAML 或 JSON 规则管理批量改名任务",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    plan = commands.add_parser("plan", help="扫描目录并创建任务", allow_abbrev=False)
    plan.add_argument(
        "--dir", type=Path, default=Path("."), help="待处理目录，默认当前目录"
    )
    plan.add_argument("--rule", type=Path, required=True, help="YAML 或 JSON 规则文件")
    engine = plan.add_mutually_exclusive_group()
    engine.add_argument("--kernel", action="store_true", help="使用新内核（默认）")
    engine.add_argument("--legacy", action="store_true", help="回退到旧内核")
    plan.add_argument("--json", action="store_true", help="输出 JSON")
    plan.add_argument("--no-color", action="store_true", help="禁用彩色输出")

    edit = commands.add_parser("edit", help="编辑任务的人工决策表", allow_abbrev=False)
    edit.add_argument(
        "batch_id", nargs="?", metavar="ID", help="省略时使用当前目录最新任务"
    )
    mode = edit.add_mutually_exclusive_group()
    mode.add_argument(
        "--print", dest="print_sheet", action="store_true", help="打印决策表"
    )
    mode.add_argument(
        "--stdin", dest="read_stdin", action="store_true", help="从标准输入读取决策表"
    )
    edit.add_argument("--json", action="store_true", help="输出 JSON")
    edit.add_argument("--no-color", action="store_true", help="禁用彩色输出")

    apply = commands.add_parser(
        "apply", help="执行任务中当前可执行的文件", allow_abbrev=False
    )
    apply.add_argument(
        "batch_id", nargs="?", metavar="ID", help="省略时使用当前目录最新任务"
    )
    apply.add_argument("--json", action="store_true", help="输出 JSON")
    apply.add_argument("--no-color", action="store_true", help="禁用彩色输出")

    undo = commands.add_parser(
        "undo", help="撤销已执行文件或恢复中断任务", allow_abbrev=False
    )
    undo.add_argument(
        "batch_id", nargs="?", metavar="ID", help="省略时使用当前目录最新任务"
    )
    undo.add_argument("--no-color", action="store_true", help="禁用彩色输出")

    redo = commands.add_parser(
        "redo", help="重做已撤销任务或继续中断任务", allow_abbrev=False
    )
    redo.add_argument(
        "batch_id", nargs="?", metavar="ID", help="省略时使用当前目录最新可重做任务"
    )
    redo.add_argument("--no-color", action="store_true", help="禁用彩色输出")

    history = commands.add_parser("list", help="列出任务历史", allow_abbrev=False)
    history.add_argument("--dir", type=Path, help="只列出此目录的任务")
    history.add_argument("--json", action="store_true", help="输出 JSON")
    history.add_argument("--no-color", action="store_true", help="禁用彩色输出")

    show = commands.add_parser("show", help="查看任务详情", allow_abbrev=False)
    show.add_argument(
        "batch_id", nargs="?", metavar="ID", help="省略时使用当前目录最新任务"
    )
    show.add_argument("--json", action="store_true", help="输出 JSON")
    show.add_argument("--check", action="store_true", help="按任务就绪状态设置退出码")
    show.add_argument("--no-color", action="store_true", help="禁用彩色输出")

    discard = commands.add_parser(
        "discard", help="丢弃尚未执行的任务", allow_abbrev=False
    )
    discard.add_argument(
        "batch_id", nargs="?", metavar="ID", help="省略时使用当前目录最新任务"
    )
    discard.add_argument("--no-color", action="store_true", help="禁用彩色输出")

    return parser
