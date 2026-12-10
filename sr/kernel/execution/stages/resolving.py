"""解析阶段：按需求反向执行插件并决策字段。"""

from __future__ import annotations

from dataclasses import dataclass

from sr.kernel.execution.context import ExecutionContext
from sr.kernel.execution.pipeline import Stage
from sr.kernel.execution.result import FileOutcome, FileStatus
from sr.kernel.resolution.context import ResolutionContext
from sr.kernel.resolution.resolver import Demand, Resolver
from sr.kernel.trace import Trace


@dataclass(frozen=True, slots=True)
class ResolvingStage(Stage):
    """为每个文件解析需求字段，并写入字段决策与缺口。"""

    resolver: Resolver

    def process(self, context: ExecutionContext) -> None:
        """执行需求驱动的字段解析。"""
        demands = tuple(
            Demand(field=field, origin="render")
            for field in sorted(context.rule.render.demands)
        ) + tuple(
            Demand(field=field, origin="render", optional=True)
            for field in sorted(context.rule.render.optional_demands)
        )
        for path, parsed in context.parse.items():
            if path in context.outcomes:
                continue
            resolution = self.resolver.resolve(
                demands,
                context=ResolutionContext(
                    subject=str(path),
                    path=path,
                    suffix=path.suffix.lower(),
                    rule_name=context.rule.name,
                    graph=context.graph,
                    group=context.groups.get(path, (path,)),
                    parse=parsed.captures,
                    facts=context.facts,
                    plugins=context.plugins,
                    policies=context.rule.fields,
                    option_overrides=context.option_overrides,
                    plugin_errors=context.plugin_errors,
                ),
            )
            context.trace = context.trace.extend(resolution.trace)
            if resolution.gaps:
                context.outcomes[path] = FileOutcome(
                    path=path,
                    status=FileStatus.BLOCKED,
                    gaps=resolution.gaps,
                    error="存在未解决字段",
                    trace=Trace(resolution.trace),
                )
                continue
            context.resolutions[path] = resolution
