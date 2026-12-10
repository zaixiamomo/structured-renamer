"""实验内核的入口。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from sr.kernel.execution.context import ExecutionContext
from sr.kernel.execution.pipeline import Pipeline
from sr.kernel.execution.result import RunResult
from sr.kernel.resolution.fact import Fact
from sr.kernel.rule.rule import Rule, RuleCompiler
from sr.kernel.wiring.builder import GraphBuilder
from sr.plugin import PluginCatalog


@dataclass(frozen=True, slots=True)
class RunRequest:
    """一次内核运行所需的不可变输入。"""

    rule: Rule
    files: tuple[Path, ...]
    facts: tuple[Fact, ...] = ()
    # 由外围注入的实例选项覆盖；规则里的静态选项仍在 PluginBinding.options。
    option_overrides: Mapping[str, Mapping[str, object]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Engine:
    """内核唯一入口。

    大致阶段：编译规则 → 组装字段图 → parse → group → bind → resolve
    → render。这里只固定依赖关系，不写运行逻辑。
    """

    compiler: RuleCompiler
    catalog: PluginCatalog
    graph_builder: GraphBuilder
    pipeline: Pipeline

    def run(self, request: RunRequest) -> RunResult:
        """编译规则、解析需求并生成逐文件结果。

        只依赖注入的编译器、插件目录、图构建器和管线，不读写文件、
        不读取环境变量；文件扫描与状态持久化由外围负责。
        """
        compiled = self.compiler.compile(request.rule)
        manifests = {
            binding.name: self.catalog.manifest(binding.name)
            for binding in compiled.bindings.plugins
        }
        graph = self.graph_builder.build(compiled, manifests=manifests)
        context = ExecutionContext(
            rule=compiled,
            graph=graph,
            files=request.files,
            facts=request.facts,
            option_overrides=request.option_overrides,
        )
        self.pipeline.run(context)
        return RunResult(
            rule=compiled,
            files=dict(context.outcomes),
            trace=context.trace,
        )
