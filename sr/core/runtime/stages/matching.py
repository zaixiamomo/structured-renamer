"""按规则和 parse 分支匹配文件名主体。"""

import math
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from sr.core.compilation.rule import CompiledRule
from sr.core.compilation.template import LiteralText
from sr.core.compilation.template_branch import CompiledTemplateBranch
from sr.core.compilation.token import CompiledToken
from sr.core.contracts.values import TokenValue
from sr.core.resolution.gap import Gap, make_gap
from sr.core.runtime.context import PipelineContext
from sr.core.runtime.errors import UnmatchedError
from sr.core.runtime.pipeline import PipelineStage
from sr.core.runtime.state import FileState

# Unicode 最大码点数，用于把字符类别大小换算成信息量。
_ALPHABET = 0x110000
_LOG_ALPHABET = math.log2(_ALPHABET)


class MatchingStage(PipelineStage):
    """为每个文件选定唯一的规则和 parse 分支。"""

    def process(self, context: PipelineContext) -> None:
        """匹配每个待处理文件的名称主体。"""
        for path in context.pending:
            with context.file_scope("matching", path):
                matched, gap = self._match_file(
                    path, path.stem, context.rules, context.files[path]
                )
                if gap is not None:
                    file = context.files[path]
                    context.files[path] = replace(file, gaps=(*file.gaps, gap))
                    continue
                if matched is None:
                    raise UnmatchedError("matching", ValueError("未匹配任何规则"))
                context.files[path] = matched

    def _match_file(
        self,
        path: Path,
        text: str,
        rules: tuple[CompiledRule, ...],
        file: FileState,
    ) -> tuple[FileState | None, Gap | None]:
        """在全部规则中选出唯一匹配。"""
        matches: list[FileState] = []
        rule_names: list[str] = []
        for rule in rules:
            matched, gap = self._match_rule(path, text, rule, file)
            if gap is not None:
                return None, gap
            if matched is not None:
                matches.append(matched)
                rule_names.append(rule.name)
        if not matches:
            raise UnmatchedError("matching", ValueError("未匹配任何规则"))
        if len(matches) > 1:
            names = ",".join(sorted(set(rule_names)))
            return (
                None,
                make_gap(
                    subject=str(path),
                    field="rule",
                    code="ambiguous",
                    scope=f"matching|kind=rules|rules={names}|code=ambiguous",
                    reason="同时匹配多个规则",
                    blocks=(str(path),),
                ),
            )
        return matches[0], None

    def _match_rule(
        self,
        path: Path,
        text: str,
        rule: CompiledRule,
        file: FileState,
    ) -> tuple[FileState | None, Gap | None]:
        """在规则内按具体度选出唯一分支。"""
        matches: list[tuple[FileState, float, int]] = []
        for index, branch in enumerate(rule.parse):
            tokens = branch.match(text, file=file)
            if tokens is None:
                continue
            matches.append(
                (
                    replace(file, rule=rule, parse=branch, captures=tokens),
                    self._specificity(branch, tokens),
                    index,
                )
            )
        if not matches:
            return None, None
        best = max(score for _, score, _ in matches)
        selected = [item for item in matches if item[1] == best]
        # 同等具体度视为歧义，而不是依赖声明顺序。
        if len(selected) > 1:
            indices = ", ".join(str(item[2] + 1) for item in selected)
            return (
                None,
                make_gap(
                    subject=str(path),
                    field="rule",
                    code="ambiguous",
                    scope=(
                        f"matching|kind=branch|rule={rule.name}"
                        f"|branches={indices}|code=ambiguous"
                    ),
                    reason=f"规则内存在同等严格的分支：{indices}",
                    blocks=(str(path),),
                ),
            )
        return selected[0][0], None

    def _specificity(
        self,
        branch: CompiledTemplateBranch,
        captures: Mapping[str, TokenValue],
    ) -> float:
        """估算分支对文本的约束强度。"""
        score = 0.0
        for part in branch.template.parts:
            if isinstance(part, LiteralText):
                # 字面量每字符提供 log2(字母表) 的约束。
                score += len(part.text) * _LOG_ALPHABET
                continue
            if not isinstance(part, CompiledToken):
                continue
            classify = part.classify
            if classify is None or not classify.classifiers:
                continue
            captured = captures.get(part.name)
            length = len(captured.raw) if captured is not None else 1
            size = min(classify.size, _ALPHABET)
            # 类别越小，命中字符携带的约束越强；捕获越长权重越高。
            if size > 0:
                score += length * math.log2(_ALPHABET / size)
        return score
