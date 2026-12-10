"""输出分支选择的条件读取和错误边界。"""

import unittest
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.adapters.legacy import YamlCodec
from sr.core.contracts.extender import Extender
from sr.core.contracts.values import SystemValue, TokenValue
from sr.core.resolution.fact import Fact
from sr.core.runtime.context import PipelineContext
from sr.core.runtime.errors import FileError, PipelineError
from sr.core.runtime.evaluator import Evaluator
from sr.core.runtime.run import run_compiled
from sr.core.runtime.stages.selecting import SelectingStage, _ConditionFields
from sr.core.runtime.state import FileState
from tests.support.compilers import rule_compiler
from tests.support.harness import compile_rule


class _Boom(Extender):
    """总是失败的生产者。"""

    name = "boom"
    input_ports = ("value",)
    output_ports = ("value",)

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """抛出错误。"""
        raise ValueError("boom")


def _value(text: str) -> TokenValue:
    """构造测试词段值。"""
    return TokenValue(value=text, raw=text, operations=())


class SelectingStageTest(unittest.TestCase):
    """验证选择阶段的前置条件和条件读取。"""

    _RULE = """
name: select
parse:
  - template: "{title}"
render:
  - template: "{title}-marked"
    condition: 'exists(tag)'
  - template: "{title}"
"""

    def test_requires_bound_evaluator(self) -> None:
        """没有绑定求值器时违反阶段顺序。"""
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: FileState(path=path)},
            rules=(),
        )
        with self.assertRaisesRegex(PipelineError, "尚未完成来源绑定"):
            SelectingStage().process(context)

    def test_requires_match_and_group(self) -> None:
        """文件缺少规则或分组时违反阶段顺序。"""
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: FileState(path=path)},
            rules=(),
            evaluator=Evaluator({}, extenders={}, producers={}),
        )
        context.pending = {path: None}
        with self.assertRaisesRegex(PipelineError, "尚未完成匹配、分组或来源绑定"):
            SelectingStage().process(context)

    def test_exists_uses_fact_and_falls_back(self) -> None:
        """exists 命中人工事实时选择条件分支，否则使用兜底。"""
        compiled = compile_rule(self._RULE)
        with TemporaryDirectory() as root:
            path = Path(root) / "A.txt"
            fact = Fact(subject=str(path), field="tag", value="x", source="human")
            marked = run_compiled((path,), (compiled,), facts=(fact,))[path]
            plain = run_compiled((path,), (compiled,))[path]
        self.assertEqual(marked.result, "A-marked")
        self.assertEqual(plain.result, "A")

    def test_failing_producer_in_condition_is_file_error(self) -> None:
        """条件读取失败的生产者时按文件错误处理，不回退。"""
        rule = rule_compiler({"test:boom": _Boom}).compile(
            YamlCodec().decode(
                """
name: select
parse:
  - template: "{title}"
render:
  - template: "{title}-{year}"
    condition: 'exists(year)'
  - template: "{title}"
extensions:
  - name: test:boom
    inputs:
      value: title
    outputs:
      value: year
"""
            )
        )
        with TemporaryDirectory() as root:
            path = Path(root) / "A.txt"
            state = run_compiled(
                (path,),
                (rule,),
                extenders={"test:boom": _Boom()},
            )[path]
        self.assertIsInstance(state.error, FileError)
        self.assertIsNone(state.result)
        self.assertEqual(state.gaps, ())

    def test_condition_fields_iter_len_and_contains(self) -> None:
        """条件字段映射只暴露捕获和生产者名称。"""
        path = Path.cwd() / "a.txt"
        rule = compile_rule(self._RULE)
        state = FileState(
            path=path,
            rule=rule,
            parse=rule.parse[0],
            captures={"title": _value("A")},
            group=(path,),
        )
        evaluator = Evaluator(
            {path: state},
            extenders={},
            producers={path: {}},
        )
        fields = _ConditionFields(evaluator, path)
        self.assertEqual(list(fields), ["title"])
        self.assertEqual(len(fields), 1)
        self.assertIn("title", fields)
        self.assertNotIn("missing", fields)
        self.assertNotIn(1, fields)


if __name__ == "__main__":
    unittest.main()
