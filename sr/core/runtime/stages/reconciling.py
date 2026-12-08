"""按字段策略判定来源事实并阻断未解决文件。"""

from dataclasses import replace
from pathlib import Path

from sr.core.compilation.token import CompiledToken
from sr.core.contracts.values import TokenValue
from sr.core.resolution.decision import DecisionStatus, decide
from sr.core.resolution.gap import Gap, make_gap
from sr.core.runtime.context import PipelineContext
from sr.core.runtime.errors import PipelineError
from sr.core.runtime.evaluator import Evaluator
from sr.core.runtime.pipeline import PipelineStage


class ReconcilingStage(PipelineStage):
    """对声明了来源策略的字段做事实判定。"""

    def process(self, context: PipelineContext) -> None:
        """判定所选正文中的策略字段，未解决时阻断整个文件。"""
        evaluator = context.require_evaluator()
        for path in tuple(context.pending):
            file = context.files[path]
            if file.rule is None or file.render is None:
                raise PipelineError("尚未完成匹配或正文选择，请先执行前置阶段")
            names = dict.fromkeys(
                part.name
                for part in file.render.template.parts
                if isinstance(part, CompiledToken)
            )
            resolved: dict[str, TokenValue] = {}
            gaps: list[Gap] = []
            for name in self._decision_order(evaluator, path, tuple(names)):
                policy = file.rule.fields.get(name)
                if policy is None:
                    continue
                observation = evaluator.observe(path, name)
                decision = decide(
                    subject=str(path),
                    field=name,
                    observation=observation,
                    allowed=policy.allowed,
                    required=policy.required,
                )
                if (
                    decision.status == DecisionStatus.ACCEPTED
                    and decision.value is not None
                ):
                    value = TokenValue(
                        value=decision.value,
                        raw=decision.value,
                        operations=(),
                    )
                    resolved[name] = value
                    # 判定值回灌求值器，让扩展输入和渲染读取同一个最终值。
                    evaluator.set_resolved(path, name, value)
                    continue
                # 同一原因使用公共 scope，让相同问题的多个文件合并成一个 Gap
                code = decision.code or decision.status.value
                gaps.append(
                    make_gap(
                        subject=str(path),
                        field=name,
                        code=code,
                        scope=f"policy|field={name}|code={code}",
                        reason=decision.reason,
                        blocks=(str(path),),
                    )
                )
            if gaps:
                context.files[path] = replace(file, gaps=(*file.gaps, *gaps))
                continue
            context.files[path] = replace(file, resolved=resolved)

    def _decision_order(
        self,
        evaluator: Evaluator,
        path: Path,
        names: tuple[str, ...],
    ) -> tuple[str, ...]:
        """按生产者依赖排序，保证上游字段先判定。"""
        ordered: list[str] = []
        visited: set[str] = set()
        for name in names:
            self._visit(evaluator, path, name, ordered, visited, set())
        return tuple(ordered)

    def _visit(
        self,
        evaluator: Evaluator,
        path: Path,
        name: str,
        ordered: list[str],
        visited: set[str],
        active: set[str],
    ) -> None:
        """深度优先收集字段的生产者输入。"""
        # 循环依赖留给求值阶段报告，这里只避免重复遍历。
        if name in visited or name in active:
            return
        active.add(name)
        for producer in evaluator.producers[path].get(name, ()):
            for token in producer.inputs.values():
                self._visit(evaluator, path, token.name, ordered, visited, active)
        active.remove(name)
        visited.add(name)
        ordered.append(name)
