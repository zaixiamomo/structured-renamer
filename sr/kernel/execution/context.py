"""执行管线共享状态。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from sr.kernel.execution.result import FileOutcome
from sr.kernel.resolution.fact import Fact
from sr.kernel.resolution.resolver import Resolution
from sr.kernel.rule.parse import ParseResult
from sr.kernel.rule.rule import CompiledRule
from sr.kernel.trace import Trace
from sr.kernel.wiring.graph import BindingGraph
from sr.plugin import Plugin


@dataclass(slots=True)
class ExecutionContext:
    """一次内核运行的共享状态。

    阶段之间只通过这里交换数据，避免每个阶段各自定义一套输入输出。
    这里保存的是运行期状态，不进入持久化格式。
    """

    rule: CompiledRule
    graph: BindingGraph
    files: tuple[Path, ...]
    facts: tuple[Fact, ...] = ()
    option_overrides: Mapping[str, Mapping[str, object]] = field(default_factory=dict)
    parse: dict[Path, ParseResult] = field(default_factory=dict)
    groups: dict[Path, tuple[Path, ...]] = field(default_factory=dict)
    plugins: dict[str, Plugin] = field(default_factory=dict)
    plugin_errors: dict[str, str] = field(default_factory=dict)
    resolutions: dict[Path, Resolution] = field(default_factory=dict)
    outcomes: dict[Path, FileOutcome] = field(default_factory=dict)
    trace: Trace = field(default_factory=Trace)
