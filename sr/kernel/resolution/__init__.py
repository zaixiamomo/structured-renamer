"""事实、字段决策、缺口与需求驱动解析。"""

from sr.kernel.resolution.context import ResolutionContext
from sr.kernel.resolution.decision import Decision, DecisionStatus, decide
from sr.kernel.resolution.fact import Fact, Observation, Outcome, OutcomeStatus
from sr.kernel.resolution.gap import Gap, GapCode, aggregate_gaps, make_gap
from sr.kernel.resolution.resolver import (
    DefaultResolver,
    Demand,
    FieldResolution,
    FieldStatus,
    PluginRun,
    PluginRunStatus,
    Resolution,
    Resolver,
)

__all__ = [
    "Decision",
    "DecisionStatus",
    "DefaultResolver",
    "Demand",
    "Fact",
    "FieldResolution",
    "FieldStatus",
    "Gap",
    "GapCode",
    "Observation",
    "Outcome",
    "OutcomeStatus",
    "PluginRun",
    "PluginRunStatus",
    "Resolution",
    "ResolutionContext",
    "Resolver",
    "aggregate_gaps",
    "decide",
    "make_gap",
]
