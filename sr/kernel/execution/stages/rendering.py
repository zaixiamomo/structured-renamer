"""渲染阶段：把已决策字段组合为名称主体。"""

from __future__ import annotations

from pathlib import Path

from sr.kernel.execution.context import ExecutionContext
from sr.kernel.execution.pipeline import Stage
from sr.kernel.execution.result import FileOutcome, FileStatus
from sr.kernel.resolution.gap import Gap, make_gap
from sr.kernel.resolution.resolver import FieldStatus
from sr.kernel.rule.condition import FileInfo
from sr.kernel.rule.render import CompiledRenderBranch
from sr.kernel.trace import Trace


class RenderingStage(Stage):
    """按 render 分支生成每个文件的名称主体。"""

    def process(self, context: ExecutionContext) -> None:
        """把名称主体写入上下文。"""
        for path in context.parse:
            if path in context.outcomes:
                continue
            resolution = context.resolutions.get(path)
            if resolution is None:
                context.outcomes[path] = FileOutcome(
                    path=path,
                    status=FileStatus.FAILED,
                    error="字段解析未完成",
                )
                continue
            values = {
                name: item.value
                for name, item in resolution.fields.items()
                if item.status == FieldStatus.RESOLVED
            }
            branch, gap = self._select_branch(
                context.rule.render.branches,
                values,
                path,
            )
            if gap is not None:
                context.outcomes[path] = FileOutcome(
                    path=path,
                    status=FileStatus.BLOCKED,
                    gaps=(gap,),
                    error=gap.reason,
                    trace=Trace(resolution.trace),
                )
                continue
            assert branch is not None
            try:
                branch_values = {name: values[name] for name in branch.fields}
                body = branch.render(branch_values)
            except (KeyError, TypeError, ValueError) as exc:
                gap = self._gap(path, "invalid", f"渲染失败：{exc}")
                context.outcomes[path] = FileOutcome(
                    path=path,
                    status=FileStatus.BLOCKED,
                    gaps=(gap,),
                    error=gap.reason,
                    trace=Trace(resolution.trace),
                )
                continue
            context.outcomes[path] = FileOutcome(
                path=path,
                status=FileStatus.PLANNED,
                body=body,
                fields=branch_values,
                trace=Trace(resolution.trace),
            )

    def _select_branch(
        self,
        branches: tuple[CompiledRenderBranch, ...],
        values: dict[str, object],
        path: Path,
    ) -> tuple[CompiledRenderBranch | None, Gap | None]:
        """按条件选择唯一的 render 分支。"""
        selected: CompiledRenderBranch | None = None
        fallbacks: list[CompiledRenderBranch] = []
        file_info = FileInfo(path)
        for branch in branches:
            # 条件分支的模板字段是可选需求；字段不齐时该分支不可执行。
            if not all(name in values for name in branch.fields):
                continue
            condition = branch.template.condition
            if not condition.text.strip():
                fallbacks.append(branch)
                continue
            try:
                matched = condition.evaluate(values, file=file_info)
            except (KeyError, TypeError, ValueError) as exc:
                return None, self._gap(path, "missing", f"条件求值失败：{exc}")
            if matched:
                if selected is not None:
                    return None, self._gap(
                        path,
                        "ambiguous",
                        "多个 render 条件同时成立",
                    )
                selected = branch
        if selected is not None:
            return selected, None
        if len(fallbacks) > 1:
            return None, self._gap(path, "ambiguous", "多个无条件 render 分支")
        if not fallbacks:
            return None, self._gap(path, "insufficient", "没有可用的 render 分支")
        return fallbacks[0], None

    @staticmethod
    def _gap(path: Path, code: str, reason: str) -> Gap:
        """构造渲染阶段缺口。"""
        return make_gap(
            subject=str(path),
            field="render",
            code=code,
            scope="render",
            reason=reason,
        )
