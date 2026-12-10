"""需求驱动的字段解析与插件执行。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol

from sr.kernel.resolution.context import ResolutionContext
from sr.kernel.resolution.decision import Decision, DecisionStatus, decide
from sr.kernel.resolution.fact import Fact, Observation, Outcome, OutcomeStatus
from sr.kernel.resolution.gap import Gap, GapCode, make_gap
from sr.kernel.rule.transform import TransformCompiled, TransformCompiler
from sr.kernel.space.binding import PluginBinding
from sr.kernel.trace import TraceEvent, TraceKind
from sr.kernel.wiring.graph import FieldNode, PluginNode
from sr.plugin import PluginContext, PluginResult


class FieldStatus(str, Enum):
    """一个字段在一次文件求值中的状态。"""

    RESOLVED = "resolved"
    BLOCKED = "blocked"
    SKIPPED = "skipped"


class PluginRunStatus(str, Enum):
    """一次插件调用的状态。"""

    PRODUCED = "produced"
    SKIPPED = "skipped"
    FAILED = "failed"
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class Demand:
    """一个字段需求及其来源。

    `optional` 为 True 时只尝试解析；字段缺失或冲突不会单独阻断文件。
    """

    field: str
    origin: str
    optional: bool = False


@dataclass(frozen=True, slots=True)
class PluginRun:
    """一次插件调用的输入、输出和结果。"""

    instance: str
    inputs: Mapping[str, object] = field(default_factory=dict)
    outputs: Mapping[str, object] = field(default_factory=dict)
    status: PluginRunStatus = PluginRunStatus.SKIPPED
    reason: str = ""


@dataclass(frozen=True, slots=True)
class FieldResolution:
    """一个字段的最终解析结果。"""

    field: str
    status: FieldStatus
    value: object | None = None
    observation: Observation | None = None
    decision: Decision | None = None
    gaps: tuple[Gap, ...] = ()


@dataclass(frozen=True, slots=True)
class Resolution:
    """一个文件的字段解析结果。"""

    fields: Mapping[str, FieldResolution] = field(default_factory=dict)
    plugins: tuple[PluginRun, ...] = ()
    gaps: tuple[Gap, ...] = ()
    trace: tuple[TraceEvent, ...] = ()


class Resolver(Protocol):
    """从需求字段出发，反向解析插件依赖并执行。"""

    def resolve(
        self,
        demands: tuple[Demand, ...],
        *,
        context: ResolutionContext,
    ) -> Resolution:
        """解析一个文件的全部需求字段。"""
        ...


class DefaultResolver:
    """按字段决策屏障执行插件与事实判定。"""

    def __init__(self) -> None:
        """创建端口加工链编译器与缓存。"""
        self._transforms = TransformCompiler()
        self._transform_cache: dict[str, TransformCompiled] = {}

    def resolve(
        self,
        demands: tuple[Demand, ...],
        *,
        context: ResolutionContext,
    ) -> Resolution:
        """解析一个文件的全部需求字段。"""
        self._context = context
        self._fields: dict[str, FieldResolution] = {}
        self._active: list[str] = []
        self._plugin_runs: dict[str, PluginRun] = {}
        self._plugin_facts: dict[str, tuple[Fact, ...]] = {}
        self._plugin_outcomes: dict[str, tuple[Outcome, ...]] = {}
        self._plugin_gaps: dict[str, tuple[Gap, ...]] = {}
        self._running_plugins: set[str] = set()
        self._gaps: list[Gap] = []
        self._trace: list[TraceEvent] = []

        for demand in demands:
            self._trace.append(
                TraceEvent(
                    TraceKind.DEMAND,
                    field=demand.field,
                    reason=demand.origin,
                )
            )
            self._resolve_field(
                demand.field,
                demand.origin,
                optional=demand.optional,
            )
        return Resolution(
            fields=dict(self._fields),
            plugins=tuple(self._plugin_runs.values()),
            gaps=tuple(self._gaps),
            trace=tuple(self._trace),
        )

    def _resolve_field(
        self,
        field: str,
        origin: str,
        *,
        optional: bool = False,
    ) -> FieldResolution:
        """解析单个字段，并在字段层收敛所有来源。"""
        if field in self._fields:
            return self._fields[field]
        if field in self._active:
            if optional:
                return self._skipped(field)
            return self._blocked(
                field,
                GapCode.CYCLE,
                f"字段循环依赖：{field}",
                origin,
            )
        node = self._context.graph.fields.get(field)
        if node is None:
            if optional:
                return self._skipped(field)
            return self._blocked(
                field,
                GapCode.UNBOUND,
                f"字段不在公共空间中：{field}",
                origin,
            )

        self._active.append(field)
        try:
            facts: list[Fact] = []
            outcomes: list[Outcome] = []
            self._collect_base(field, facts, outcomes)

            self_producers = tuple(
                name for name in node.producers if field in self._plugin_inputs(name)
            )
            for name in node.producers:
                if name in self_producers:
                    continue
                produced_facts, produced_outcomes = self._run_plugin(name)
                facts.extend(fact for fact in produced_facts if fact.field == field)
                outcomes.extend(
                    outcome for outcome in produced_outcomes if outcome.field == field
                )

            # 递归求值时可能已经由循环检测写入了当前字段的阻断结果。
            reentrant = self._fields.get(field)
            if reentrant is not None:
                return reentrant

            base = self._decide(field, facts, outcomes)
            if self_producers:
                if base.status != DecisionStatus.ACCEPTED:
                    validation_gaps = self._validation_gaps(node)
                    if validation_gaps:
                        return self._stop_for_validation(
                            field,
                            facts,
                            outcomes,
                            validation_gaps,
                        )
                    if optional:
                        return self._skipped(
                            field,
                            facts,
                            outcomes,
                            base,
                        )
                    return self._blocked(
                        field,
                        base.code or GapCode.MISSING,
                        base.reason,
                        origin,
                        facts=tuple(facts),
                        outcomes=tuple(outcomes),
                        decision=base,
                    )
                assert base.value is not None
                for name in self_producers:
                    produced_facts, produced_outcomes = self._run_plugin(
                        name,
                        override={field: base.value},
                    )
                    facts.extend(fact for fact in produced_facts if fact.field == field)
                    outcomes.extend(
                        outcome
                        for outcome in produced_outcomes
                        if outcome.field == field
                    )

            reentrant = self._fields.get(field)
            if reentrant is not None:
                return reentrant

            validation_gaps = self._validation_gaps(node)
            if validation_gaps:
                return self._stop_for_validation(
                    field,
                    facts,
                    outcomes,
                    validation_gaps,
                )
            return self._finish(
                field,
                origin,
                facts,
                outcomes,
                optional=optional,
            )
        finally:
            self._active.pop()

    def _collect_base(
        self,
        field: str,
        facts: list[Fact],
        outcomes: list[Outcome],
    ) -> None:
        """收集 parse 捕获和外部事实。"""
        if field in self._context.parse:
            value = self._context.parse[field]
            facts.append(
                Fact(
                    subject=self._context.subject,
                    field=field,
                    value=value,
                    source="filename",
                )
            )
            outcomes.append(
                Outcome(
                    subject=self._context.subject,
                    field=field,
                    status=OutcomeStatus.PRODUCED,
                    source="filename",
                )
            )
        for fact in self._context.facts:
            if fact.subject == self._context.subject and fact.field == field:
                facts.append(fact)
                outcomes.append(
                    Outcome(
                        subject=self._context.subject,
                        field=field,
                        status=OutcomeStatus.PRODUCED,
                        source=fact.source,
                    )
                )

    def _run_plugin(
        self,
        name: str,
        *,
        override: Mapping[str, object] | None = None,
    ) -> tuple[tuple[Fact, ...], tuple[Outcome, ...]]:
        """执行一次插件；成功或失败结果都缓存。"""
        if name in self._plugin_facts:
            return self._plugin_facts[name], self._plugin_outcomes[name]

        node = self._context.graph.plugins[name]
        binding = node.binding
        if name in self._running_plugins:
            return self._record_plugin_failure(name, binding, "插件循环依赖")
        self._running_plugins.add(name)
        try:
            return self._execute_plugin(name, node, override)
        finally:
            self._running_plugins.discard(name)

    def _execute_plugin(
        self,
        name: str,
        node: PluginNode,
        override: Mapping[str, object] | None,
    ) -> tuple[tuple[Fact, ...], tuple[Outcome, ...]]:
        """真正执行插件并生成输出事实。"""
        binding = node.binding
        manifest = node.manifest
        plugin = self._context.plugins.get(name)
        if plugin is None:
            reason = self._context.plugin_errors.get(name, "插件实例未创建")
            return self._record_plugin_failure(name, binding, reason)

        run_context = PluginContext(
            path=self._context.path,
            suffix=self._context.suffix,
            group=self._context.group,
            metadata={"rule_name": self._context.rule_name},
        )
        try:
            if not plugin.supports(run_context):
                return self._record_plugin_skip(name, binding, "插件不适用于当前文件")
        except Exception as exc:  # noqa: BLE001 - 单插件失败必须保留为终态
            return self._record_plugin_failure(name, binding, str(exc))

        inputs: dict[str, object] = {}
        for item in binding.inputs:
            port = next(port for port in manifest.inputs if port.name == item.port)
            if override is not None and item.field in override:
                inputs[item.port] = override[item.field]
                continue
            resolved = self._resolve_field(
                item.field,
                name,
                optional=not port.required,
            )
            if resolved.status != FieldStatus.RESOLVED:
                if port.required:
                    reason = f"上游字段未解析：{item.field}"
                    return self._record_plugin_skip(name, binding, reason)
                continue
            inputs[item.port] = self._clean(item.transform, resolved.value)

        options = dict(binding.options)
        options.update(self._context.option_overrides.get(name, {}))
        try:
            result = plugin.run(inputs, options, run_context)
        except Exception as exc:  # noqa: BLE001 - 单插件失败必须保留为终态
            return self._record_plugin_failure(name, binding, str(exc))

        if result.violations:
            return self._record_plugin_violations(
                name,
                binding,
                inputs,
                result,
            )

        facts: list[Fact] = []
        outcomes: list[Outcome] = []
        for item in binding.outputs:
            value = result.outputs.get(item.port)
            if value is None:
                reason = f"缺少输出端口：{item.port}"
                outcomes.append(
                    Outcome(
                        subject=self._context.subject,
                        field=item.field,
                        status=OutcomeStatus.FAILED,
                        source=_source(binding, name),
                        reason=reason,
                    )
                )
                self._trace.append(
                    TraceEvent(
                        TraceKind.GAP,
                        field=item.field,
                        plugin=name,
                        reason="failed",
                        detail=reason,
                    )
                )
                continue
            value = self._clean(item.transform, value)
            source = _source(binding, name)
            facts.append(
                Fact(
                    subject=self._context.subject,
                    field=item.field,
                    value=value,
                    source=source,
                )
            )
            outcomes.append(
                Outcome(
                    subject=self._context.subject,
                    field=item.field,
                    status=OutcomeStatus.PRODUCED,
                    source=source,
                )
            )
            self._trace.append(
                TraceEvent(
                    TraceKind.PRODUCER,
                    field=item.field,
                    plugin=name,
                    reason="produced",
                )
            )
        self._plugin_runs[name] = PluginRun(
            instance=name,
            inputs=dict(inputs),
            outputs=dict(result.outputs),
            status=PluginRunStatus.PRODUCED,
            reason="",
        )
        self._plugin_facts[name] = tuple(facts)
        self._plugin_outcomes[name] = tuple(outcomes)
        return self._plugin_facts[name], self._plugin_outcomes[name]

    def _record_plugin_violations(
        self,
        name: str,
        binding: PluginBinding,
        inputs: Mapping[str, object],
        result: PluginResult,
    ) -> tuple[tuple[Fact, ...], tuple[Outcome, ...]]:
        """把插件内部验证失败转成缺口，并扣留本次输出。"""
        port_to_field = {
            item.port: item.field for item in (*binding.inputs, *binding.outputs)
        }
        gaps: list[Gap] = []
        for violation in result.violations:
            mapped = tuple(
                port_to_field.get(field, field) for field in violation.fields
            )
            gap_field = (
                mapped[0]
                if mapped
                else (binding.outputs[0].field if binding.outputs else name)
            )
            gaps.append(
                make_gap(
                    subject=self._context.subject,
                    field=gap_field,
                    code=violation.code or GapCode.INVALID,
                    scope=f"validation:{name}",
                    reason=violation.reason or "验证失败",
                    causes=(name, *mapped),
                )
            )
            self._trace.append(
                TraceEvent(
                    TraceKind.VALIDATION,
                    field=gap_field,
                    plugin=name,
                    reason="invalid",
                    detail=violation.reason,
                )
            )
        self._gaps.extend(gaps)
        self._plugin_gaps[name] = tuple(gaps)
        reason = "；".join(
            violation.reason or violation.code for violation in result.violations
        )
        outcomes = tuple(
            Outcome(
                subject=self._context.subject,
                field=item.field,
                status=OutcomeStatus.INVALID,
                source=_source(binding, name),
                reason=reason,
            )
            for item in binding.outputs
        )
        self._plugin_runs[name] = PluginRun(
            instance=name,
            inputs=dict(inputs),
            outputs=dict(result.outputs),
            status=PluginRunStatus.INVALID,
            reason=reason,
        )
        self._plugin_facts[name] = ()
        self._plugin_outcomes[name] = outcomes
        return (), outcomes

    def _clean(self, transform: str, value: object) -> object:
        """按端口加工链清洗字段值。"""
        if not transform:
            return value
        compiled = self._transform_cache.get(transform)
        if compiled is None:
            compiled = self._transforms.compile(transform)
            self._transform_cache[transform] = compiled
        return compiled.clean(str(value))

    def _stop_for_validation(
        self,
        field: str,
        facts: list[Fact],
        outcomes: list[Outcome],
        gaps: tuple[Gap, ...],
    ) -> FieldResolution:
        """用已记录的验证缺口阻断字段，避免生成重复缺口。"""
        resolution = FieldResolution(
            field=field,
            status=FieldStatus.BLOCKED,
            observation=Observation(tuple(facts), tuple(outcomes)),
            gaps=gaps,
        )
        self._fields[field] = resolution
        return resolution

    def _record_plugin_skip(
        self,
        name: str,
        binding: PluginBinding,
        reason: str,
    ) -> tuple[tuple[Fact, ...], tuple[Outcome, ...]]:
        """记录插件不适用或上游缺失。"""
        outcomes = tuple(
            Outcome(
                subject=self._context.subject,
                field=item.field,
                status=OutcomeStatus.SKIPPED,
                source=_source(binding, name),
                reason=reason,
            )
            for item in binding.outputs
        )
        for item in binding.outputs:
            self._trace.append(
                TraceEvent(
                    TraceKind.SKIP,
                    field=item.field,
                    plugin=name,
                    reason=reason,
                )
            )
        self._plugin_runs[name] = PluginRun(
            instance=name,
            status=PluginRunStatus.SKIPPED,
            reason=reason,
        )
        self._plugin_facts[name] = ()
        self._plugin_outcomes[name] = outcomes
        return (), outcomes

    def _record_plugin_failure(
        self,
        name: str,
        binding: PluginBinding,
        reason: str,
    ) -> tuple[tuple[Fact, ...], tuple[Outcome, ...]]:
        """记录插件执行失败。"""
        outcomes = tuple(
            Outcome(
                subject=self._context.subject,
                field=item.field,
                status=OutcomeStatus.FAILED,
                source=_source(binding, name),
                reason=reason,
            )
            for item in binding.outputs
        )
        for item in binding.outputs:
            self._trace.append(
                TraceEvent(
                    TraceKind.GAP,
                    field=item.field,
                    plugin=name,
                    reason="failed",
                    detail=reason,
                )
            )
        self._plugin_runs[name] = PluginRun(
            instance=name,
            status=PluginRunStatus.FAILED,
            reason=reason,
        )
        self._plugin_facts[name] = ()
        self._plugin_outcomes[name] = outcomes
        return (), outcomes

    def _decide(
        self,
        field: str,
        facts: list[Fact],
        outcomes: list[Outcome],
    ) -> Decision:
        """对字段当前收集到的事实做决策。"""
        return decide(
            subject=self._context.subject,
            field=field,
            observation=Observation(tuple(facts), tuple(outcomes)),
            policy=self._context.policies.get(field),
        )

    def _finish(
        self,
        field: str,
        origin: str,
        facts: list[Fact],
        outcomes: list[Outcome],
        *,
        optional: bool = False,
    ) -> FieldResolution:
        """完成字段决策；可选字段失败时不生成缺口。"""
        decision = self._decide(field, facts, outcomes)
        observation = Observation(tuple(facts), tuple(outcomes))
        self._trace.append(
            TraceEvent(
                TraceKind.DECISION,
                field=field,
                reason=decision.status.value,
                detail=decision.reason,
            )
        )
        if decision.status == DecisionStatus.ACCEPTED:
            resolution = FieldResolution(
                field=field,
                status=FieldStatus.RESOLVED,
                value=decision.value,
                observation=observation,
                decision=decision,
            )
            self._fields[field] = resolution
            return resolution
        if optional:
            return self._skipped(field, facts, outcomes, decision)
        return self._blocked(
            field,
            decision.code or GapCode.MISSING,
            decision.reason,
            origin,
            facts=tuple(facts),
            outcomes=tuple(outcomes),
            decision=decision,
        )

    def _validation_gaps(self, node: FieldNode) -> tuple[Gap, ...]:
        """收集当前字段所有生产者产生的验证缺口。"""
        return tuple(
            gap for name in node.producers for gap in self._plugin_gaps.get(name, ())
        )

    def _skipped(
        self,
        field: str,
        facts: list[Fact] | tuple[Fact, ...] = (),
        outcomes: list[Outcome] | tuple[Outcome, ...] = (),
        decision: Decision | None = None,
    ) -> FieldResolution:
        """返回一个不缓存、不生成缺口的可选字段结果。"""
        return FieldResolution(
            field=field,
            status=FieldStatus.SKIPPED,
            observation=Observation(tuple(facts), tuple(outcomes)),
            decision=decision,
        )

    def _blocked(
        self,
        field: str,
        code: str,
        reason: str,
        origin: str,
        *,
        facts: tuple[Fact, ...] = (),
        outcomes: tuple[Outcome, ...] = (),
        decision: Decision | None = None,
    ) -> FieldResolution:
        """记录一个字段缺口并缓存阻断结果。"""
        gap = make_gap(
            subject=self._context.subject,
            field=field,
            code=code,
            scope=f"field:{field}",
            reason=reason,
            causes=(
                origin,
                *dict.fromkeys(fact.source for fact in facts),
            ),
        )
        self._gaps.append(gap)
        self._trace.append(
            TraceEvent(
                TraceKind.GAP,
                field=field,
                reason=code,
                detail=reason,
            )
        )
        resolution = FieldResolution(
            field=field,
            status=FieldStatus.BLOCKED,
            observation=Observation(facts, outcomes),
            decision=decision,
            gaps=(gap,),
        )
        self._fields[field] = resolution
        return resolution

    def _plugin_inputs(self, name: str) -> tuple[str, ...]:
        """返回插件节点消费的公共字段。"""
        node = self._context.graph.plugins.get(name)
        if node is None:
            return ()
        return node.input_fields


def _source(binding: PluginBinding, name: str) -> str:
    """返回字段事实使用的来源名。"""
    return binding.source or name
