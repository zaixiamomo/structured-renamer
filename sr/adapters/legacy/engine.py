"""旧 core 的规则引擎适配器。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Protocol

from sr.application.fact import Fact
from sr.application.protocols import RuleCodec
from sr.core.compilation.rule import Rule, RuleCompiler
from sr.core.compilation.template import Delimiters
from sr.core.contracts.extender import Extender
from sr.core.runtime.errors import (
    BlockedError as CoreBlockedError,
)
from sr.core.runtime.errors import (
    UnmatchedError as CoreUnmatchedError,
)
from sr.core.runtime.run import run_compiled
from sr.core.runtime.state import FileState
from sr.model.evaluation import Blocked, Evaluation, Failed, Produced, Unmatched


class ExtenderProvider(Protocol):
    """旧内核编译与运行所需的拓展能力入口。"""

    @property
    def extenders(self) -> Mapping[str, type[Extender]]:
        """返回完整能力名到拓展类的只读映射。"""
        ...

    def create_batch(self, required: Iterable[str]) -> Mapping[str, Extender]:
        """为一次运行创建所需能力实例。"""
        ...


class LegacyEngine:
    """用旧 core 编译并运行规则的引擎适配器。"""

    def __init__(
        self,
        codec: RuleCodec,
        *,
        extenders: ExtenderProvider,
        delimiters: Delimiters,
        max_workers: int = 8,
    ) -> None:
        """保存旧内核编解码器、拓展资源和运行参数。"""
        if type(max_workers) is not int or max_workers < 1:
            raise ValueError("max_workers 必须是正整数")
        self._codec = codec
        self._extenders = extenders
        self._delimiters = delimiters
        self._max_workers = max_workers

    @property
    def name(self) -> str:
        """返回旧内核的状态标记。"""
        return "legacy"

    def evaluate(
        self,
        rule_text: str,
        paths: tuple[Path, ...],
        *,
        facts: tuple[Fact, ...] = (),
    ) -> Mapping[Path, Evaluation]:
        """编译规则、创建所需拓展并运行旧 core 管线。"""
        rule = self._codec.decode(rule_text)
        if not isinstance(rule, Rule):
            raise TypeError("旧内核规则编解码器必须返回 sr.core.compilation.rule.Rule")
        compiled = RuleCompiler(
            delimiters=self._delimiters,
            extenders=self._extenders.extenders,
        ).compile(rule)
        required = (
            node.name for producers in compiled.producers.values() for node in producers
        )
        extenders = self._extenders.create_batch(required)
        states = run_compiled(
            paths,
            (compiled,),
            extenders=extenders,
            facts=facts,
            max_workers=self._max_workers,
        )
        return {path: _evaluation(state) for path, state in states.items()}


def _evaluation(state: FileState) -> Evaluation:
    """把旧 core 的单文件状态转换为应用层观测。"""
    if state.gaps or isinstance(state.error, CoreBlockedError):
        gaps = state.gaps or tuple(state.error.gaps)
        return Blocked(gaps=tuple(gaps), message=_message(state.error))
    if state.error is None:
        if state.result is None:
            return Failed("核心未返回名称主体")
        return Produced(stem=state.result)
    if isinstance(state.error, CoreUnmatchedError):
        return Unmatched(str(state.error), stage=state.error.stage)
    return Failed(_message(state.error), stage=getattr(state.error, "stage", None))


def _message(error: Exception | None) -> str:
    """返回可展示的错误文本。"""
    return "存在未解决问题" if error is None else str(error)
