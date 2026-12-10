"""解析阶段：匹配并解析文件名。"""

from __future__ import annotations

from sr.kernel.execution.context import ExecutionContext
from sr.kernel.execution.pipeline import Stage
from sr.kernel.execution.result import FileOutcome, FileStatus
from sr.kernel.resolution.gap import GapCode, make_gap
from sr.kernel.rule.condition import FileInfo
from sr.kernel.rule.parse import ParseResult


class ParsingStage(Stage):
    """为每个文件选定 parse 分支并发布 filename 来源的事实。"""

    def process(self, context: ExecutionContext) -> None:
        """把 parse 结果写入上下文。"""
        for path in context.files:
            file_info = FileInfo(path)
            matches = []
            for branch in context.rule.parse.branches:
                try:
                    matched = branch.match_score(path.stem, file=file_info)
                except (KeyError, TypeError, ValueError):
                    # parse 条件引用了未捕获的字段时，该分支不适用。
                    continue
                if matched is not None:
                    captures, score = matched
                    matches.append((branch, captures, score))
            if not matches:
                context.outcomes[path] = FileOutcome(
                    path=path,
                    status=FileStatus.UNMATCHED,
                    error="未匹配任何 parse 分支",
                )
                continue
            best = max(score for _branch, _captures, score in matches)
            selected = [
                (branch, captures)
                for branch, captures, score in matches
                if score == best
            ]
            if len(selected) > 1:
                gap = make_gap(
                    subject=str(path),
                    field="parse",
                    code=GapCode.AMBIGUOUS,
                    scope="parse",
                    reason="多个 parse 分支并列",
                )
                context.outcomes[path] = FileOutcome(
                    path=path,
                    status=FileStatus.BLOCKED,
                    gaps=(gap,),
                    error=gap.reason,
                )
                continue
            branch, captures = selected[0]
            context.parse[path] = ParseResult(branch, captures)
