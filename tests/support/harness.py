"""测试共享的规则编译、运行和终态读取。"""

from collections.abc import Iterable, Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from sr.adapters.legacy import YamlCodec
from sr.core.compilation.rule import RuleCompiled
from sr.core.contracts.extender import Extender
from sr.core.resolution.fact import Fact
from sr.core.runtime.errors import BlockedError, UnmatchedError
from sr.core.runtime.run import run_compiled
from sr.core.runtime.state import FileState
from tests.support.compilers import rule_compiler

Outcome = Literal["renamed", "blocked", "failed", "unmatched", "pending"]


def compile_rule(text: str) -> RuleCompiled:
    """把 YAML 文本编译为规则。"""
    return rule_compiler().compile(YamlCodec().decode(text))


def run_rule(
    text: str,
    stem: str,
    *,
    suffix: str = ".txt",
    facts: tuple[Fact, ...] = (),
    extenders: Mapping[str, Extender] | None = None,
    max_workers: int = 1,
) -> FileState:
    """在临时目录的单个文件上运行规则并返回文件状态。"""
    compiled = compile_rule(text)
    with TemporaryDirectory() as root:
        path = Path(root) / f"{stem}{suffix}"
        return run_compiled(
            (path,),
            (compiled,),
            facts=facts,
            extenders=extenders,
            max_workers=max_workers,
        )[path]


def run_paths(
    text: str,
    names: Iterable[str],
    *,
    extenders: Mapping[str, Extender] | None = None,
    max_workers: int = 1,
) -> dict[str, FileState]:
    """在同一个临时目录中运行多个文件名，按文件名返回状态。"""
    compiled = compile_rule(text)
    with TemporaryDirectory() as root:
        paths = tuple(Path(root) / name for name in names)
        states = run_compiled(
            paths,
            (compiled,),
            extenders=extenders,
            max_workers=max_workers,
        )
        return {path.name: states[path] for path in paths}


def outcome(state: FileState) -> Outcome:
    """把文件状态归入唯一终态。"""
    if isinstance(state.error, BlockedError):
        return "blocked"
    if isinstance(state.error, UnmatchedError):
        return "unmatched"
    if state.error is not None:
        return "failed"
    if state.result is not None:
        return "renamed"
    return "pending"


def gap_pairs(state: FileState) -> tuple[tuple[str, str], ...]:
    """按顺序返回缺口字段与问题代码。"""
    return tuple((gap.field, gap.code) for gap in state.gaps)


def snapshot_tree(root: Path) -> dict[str, str]:
    """记录目录中每个文件的相对路径和内容哈希。"""
    from hashlib import sha256

    return {
        str(path.relative_to(root)): sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }
