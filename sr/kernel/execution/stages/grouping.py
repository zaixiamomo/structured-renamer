"""分组阶段：按 parse 捕获建立组关系。"""

from __future__ import annotations

from pathlib import Path

from sr.kernel.execution.context import ExecutionContext
from sr.kernel.execution.pipeline import Stage
from sr.kernel.execution.result import FileOutcome, FileStatus
from sr.kernel.rule.group import CompiledGroupEntry


class GroupingStage(Stage):
    """根据分组声明把文件划入同一组。"""

    def process(self, context: ExecutionContext) -> None:
        """把组成员写入上下文。"""
        buckets: dict[
            tuple[int, str],
            tuple[CompiledGroupEntry, dict[Path, object]],
        ] = {}
        for path, parsed in context.parse.items():
            context.groups[path] = (path,)
            for index, entry in enumerate(context.rule.group.entries):
                value = parsed.captures.get(entry.name)
                if value is None or value == "":
                    continue
                key = (index, str(path.parent))
                if key not in buckets:
                    buckets[key] = (entry, {})
                buckets[key][1][path] = value
                break

        for entry, values in buckets.values():
            try:
                groups = entry.split(values)
            except (TypeError, ValueError) as exc:
                for path in values:
                    context.outcomes[path] = FileOutcome(
                        path=path,
                        status=FileStatus.FAILED,
                        error=f"分组失败：{exc}",
                    )
                continue
            for members in groups:
                for path in members:
                    context.groups[path] = members
