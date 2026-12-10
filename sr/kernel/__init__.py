"""实验内核的公共入口。

这里只定义内核的稳定接口与数据结构，不包含运行逻辑。
后续实现、测试和外围接入都通过这个包暴露的类型进行。

文件分工：
- rule：用户规则的声明与编译。
- space：公共字段空间、插件端口与端口绑定。
- wiring：静态字段图与图构建。
- resolution：事实、字段决策、缺口与需求驱动解析。
- execution：逐文件执行、阶段管线与内核入口。
- trace / errors：可解释轨迹与错误边界。
"""

from sr.kernel.execution import (
    Engine,
    ExecutionContext,
    FileOutcome,
    FileStatus,
    Pipeline,
    RunRequest,
    RunResult,
    Stage,
    assemble_engine,
    assemble_pipeline,
)
from sr.kernel.resolution import (
    Decision,
    DecisionStatus,
    DefaultResolver,
    Demand,
    Fact,
    FieldResolution,
    FieldStatus,
    Gap,
    GapCode,
    Observation,
    Outcome,
    OutcomeStatus,
    PluginRun,
    PluginRunStatus,
    Resolution,
    ResolutionContext,
    Resolver,
)
from sr.kernel.rule import CompiledRule, Rule, RuleCompiler, decode_rule
from sr.kernel.space import (
    Bindings,
    FieldPolicy,
    FieldSpace,
    FieldSpec,
    FieldStage,
    FieldType,
    OptionSpec,
    Plugin,
    PluginBinding,
    PluginCatalog,
    PluginContext,
    PluginManifest,
    PluginResult,
    Port,
    PortBinding,
    Violation,
)
from sr.kernel.trace import Trace, TraceEvent, TraceKind
from sr.kernel.wiring import (
    BindingGraph,
    DefaultGraphBuilder,
    FieldNode,
    GraphBuilder,
    PluginNode,
)

__all__ = [
    "BindingGraph",
    "Bindings",
    "CompiledRule",
    "Decision",
    "DecisionStatus",
    "DefaultGraphBuilder",
    "DefaultResolver",
    "Demand",
    "Engine",
    "ExecutionContext",
    "Fact",
    "FieldNode",
    "FieldPolicy",
    "FieldResolution",
    "FieldSpace",
    "FieldSpec",
    "FieldStage",
    "FieldStatus",
    "FieldType",
    "FileOutcome",
    "FileStatus",
    "Gap",
    "GapCode",
    "GraphBuilder",
    "Observation",
    "OptionSpec",
    "Outcome",
    "OutcomeStatus",
    "Pipeline",
    "Plugin",
    "PluginBinding",
    "PluginCatalog",
    "PluginContext",
    "PluginManifest",
    "PluginNode",
    "PluginResult",
    "PluginRun",
    "PluginRunStatus",
    "Port",
    "PortBinding",
    "Resolution",
    "ResolutionContext",
    "Resolver",
    "Rule",
    "RuleCompiler",
    "RunRequest",
    "RunResult",
    "Stage",
    "Trace",
    "TraceEvent",
    "TraceKind",
    "Violation",
    "assemble_engine",
    "assemble_pipeline",
    "decode_rule",
]
