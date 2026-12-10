"""实验内核的默认装配。"""

from __future__ import annotations

from sr.kernel.execution.engine import Engine
from sr.kernel.execution.pipeline import Pipeline
from sr.kernel.execution.stages import (
    BindingStage,
    GroupingStage,
    ParsingStage,
    RenderingStage,
    ResolvingStage,
)
from sr.kernel.resolution.resolver import DefaultResolver, Resolver
from sr.kernel.rule.rule import RuleCompiler
from sr.kernel.wiring.builder import DefaultGraphBuilder, GraphBuilder
from sr.plugin import PluginCatalog


def assemble_pipeline(
    *,
    catalog: PluginCatalog,
    resolver: Resolver | None = None,
) -> Pipeline:
    """按标准阶段顺序组装管线。"""
    return Pipeline(
        stages=(
            ParsingStage(),
            GroupingStage(),
            BindingStage(catalog),
            ResolvingStage(resolver or DefaultResolver()),
            RenderingStage(),
        )
    )


def assemble_engine(
    *,
    catalog: PluginCatalog,
    resolver: Resolver | None = None,
    compiler: RuleCompiler | None = None,
    graph_builder: GraphBuilder | None = None,
) -> Engine:
    """用默认实现组装内核入口。"""
    return Engine(
        compiler=compiler or RuleCompiler(),
        catalog=catalog,
        graph_builder=graph_builder or DefaultGraphBuilder(),
        pipeline=assemble_pipeline(catalog=catalog, resolver=resolver),
    )
