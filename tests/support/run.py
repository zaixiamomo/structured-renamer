"""引擎中立的规则运行辅助，供跨引擎语料测试使用。"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.adapters.kernel import KernelCodec, KernelEngine
from sr.adapters.legacy import LegacyEngine, YamlCodec
from sr.kernel import assemble_engine
from sr.model.evaluation import (
    Blocked,
    Evaluation,
    Failed,
    Produced,
    Skipped,
    Unmatched,
)
from sr.plugin import Plugin, PluginManifest
from tests.support.delimiters import TEST_DELIMITERS
from tests.support.fakes import EmptyExtenders

ENGINES = ("legacy", "kernel")


@dataclass(frozen=True, slots=True)
class RunOutcome:
    """引擎无关的单文件终态。"""

    status: str
    stem: str | None = None
    gaps: tuple[tuple[str, str], ...] = ()


class EmptyCatalog:
    """不提供任何插件的目录。"""

    def manifest(self, name: str) -> PluginManifest:
        """拒绝任何插件查询。"""
        raise ValueError(f"没有可用插件：{name}")

    def create(self, name: str, *, options: Mapping[str, object]) -> Plugin:
        """拒绝任何插件创建。"""
        raise ValueError(f"没有可用插件：{name}")


def run_rule(
    text: str,
    stem: str,
    *,
    suffix: str = ".txt",
    engine: str = "kernel",
) -> RunOutcome:
    """在临时目录的单个文件上运行规则。"""
    with TemporaryDirectory() as root:
        path = Path(root) / f"{stem}{suffix}"
        return run_paths(text, (path,), engine=engine)[path]


def run_paths(
    text: str,
    paths: tuple[Path, ...],
    *,
    engine: str = "kernel",
) -> dict[Path, RunOutcome]:
    """在同一批次上运行规则，按路径返回中立终态。"""
    outcomes = _build(engine).evaluate(text, paths)
    return {path: _outcome(outcomes.get(path)) for path in paths}


def _build(name: str) -> KernelEngine | LegacyEngine:
    """按名称构造旧内核或新内核。"""
    if name == "legacy":
        return LegacyEngine(
            YamlCodec(),
            extenders=EmptyExtenders(),
            delimiters=TEST_DELIMITERS,
        )
    if name == "kernel":
        return KernelEngine(KernelCodec(), assemble_engine(catalog=EmptyCatalog()))
    raise ValueError(f"未知引擎：{name}")


def _outcome(evaluation: Evaluation | None) -> RunOutcome:
    """把引擎观测压缩为中立终态。"""
    match evaluation:
        case Produced(stem=stem, gaps=gaps):
            return RunOutcome("renamed", stem, _pairs(gaps))
        case Blocked(gaps=gaps):
            return RunOutcome("blocked", None, _pairs(gaps))
        case Unmatched():
            return RunOutcome("unmatched")
        case Failed():
            return RunOutcome("failed")
        case Skipped():
            return RunOutcome("skipped")
        case None:
            return RunOutcome("failed")
    raise AssertionError(f"未知观测：{evaluation!r}")


def _pairs(gaps) -> tuple[tuple[str, str], ...]:
    """把缺口压缩为字段与代码。"""
    return tuple((gap.field, gap.code) for gap in gaps)
