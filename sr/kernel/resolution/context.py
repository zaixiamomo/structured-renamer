"""单文件字段解析所需的上下文。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from sr.kernel.resolution.fact import Fact
from sr.kernel.space.field import FieldPolicy
from sr.kernel.wiring.graph import BindingGraph
from sr.plugin import Plugin


@dataclass(frozen=True, slots=True)
class ResolutionContext:
    """一个文件的字段图、捕获、事实与插件实例。"""

    subject: str
    path: Path
    suffix: str
    graph: BindingGraph
    rule_name: str = ""
    group: tuple[Path, ...] = ()
    parse: Mapping[str, object] = field(default_factory=dict)
    facts: tuple[Fact, ...] = ()
    plugins: Mapping[str, Plugin] = field(default_factory=dict)
    policies: Mapping[str, FieldPolicy] = field(default_factory=dict)
    option_overrides: Mapping[str, Mapping[str, object]] = field(default_factory=dict)
    plugin_errors: Mapping[str, str] = field(default_factory=dict)
