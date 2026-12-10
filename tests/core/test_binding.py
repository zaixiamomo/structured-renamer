"""绑定阶段的契约校验和 supports 过滤。"""

import unittest
from collections.abc import Mapping
from pathlib import Path

from sr.adapters.legacy import YamlCodec
from sr.core.contracts.extender import Extender
from sr.core.contracts.values import SystemValue, TokenValue
from sr.core.runtime.context import PipelineContext
from sr.core.runtime.errors import FileError, PipelineError
from sr.core.runtime.evaluator import Evaluator
from sr.core.runtime.stages.binding import BindingStage
from sr.core.runtime.state import FileState
from tests.support.compilers import rule_compiler


class _Pass(Extender):
    """原样返回输入的能力。"""

    name = "pass"
    input_ports = ("value",)
    output_ports = ("value",)

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """返回输入值。"""
        return {"value": input_values["value"]}


class _Other(Extender):
    """端口不匹配的能力。"""

    name = "other"
    input_ports = ("value",)
    output_ports = ("other",)

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """返回错误端口。"""
        return {"other": input_values["value"]}


class _No(Extender):
    """总不适用的能力。"""

    name = "no"
    input_ports = ("value",)
    output_ports = ("value",)

    def supports(self, system_values: Mapping[str, SystemValue]) -> bool:
        """返回不适用。"""
        return False

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """返回输入值。"""
        return {"value": input_values["value"]}


class _BadSupports(Extender):
    """supports 返回非布尔值的能力。"""

    name = "bad"
    input_ports = ("value",)
    output_ports = ("value",)

    def supports(self, system_values: Mapping[str, SystemValue]) -> bool:
        """返回错误类型。"""
        return "yes"

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """返回输入值。"""
        return {"value": input_values["value"]}


class _RaisingSupports(Extender):
    """supports 抛错的能力。"""

    name = "raising"
    input_ports = ("value",)
    output_ports = ("value",)

    def supports(self, system_values: Mapping[str, SystemValue]) -> bool:
        """抛出普通异常。"""
        raise RuntimeError("supports boom")

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """返回输入值。"""
        return {"value": input_values["value"]}


_REGISTRY = {
    "test:pass": _Pass,
    "test:other": _Other,
    "test:no": _No,
    "test:bad": _BadSupports,
    "test:raising": _RaisingSupports,
}


def _rule(name: str):
    """编译一条单扩展规则。"""
    rule = YamlCodec().decode(
        f"""
name: binding
parse:
  - template: "{{title}}"
render:
  - template: "{{label}}"
extensions:
  - name: {name}
    inputs:
      value: title
    outputs:
      value: label
"""
    )
    return rule_compiler(_REGISTRY).compile(rule)


def _value(text: str) -> TokenValue:
    """构造测试词段值。"""
    return TokenValue(value=text, raw=text, operations=())


def _state(rule, path: Path, *, group: tuple[Path, ...] | None = None) -> FileState:
    """构造已完成匹配的文件状态。"""
    return FileState(
        path=path,
        rule=rule,
        parse=rule.parse[0],
        captures={"title": _value("A")},
        group=(path,) if group is None else group,
    )


class BindingStageTest(unittest.TestCase):
    """验证绑定阶段的能力实例、端口和适用性。"""

    def test_binds_applicable_producers(self) -> None:
        """适用能力进入生产者表。"""
        rule = _rule("test:pass")
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: _state(rule, path)},
            rules=(rule,),
            extenders={"test:pass": _Pass()},
        )
        BindingStage().process(context)
        self.assertIsNotNone(context.evaluator)
        assert context.evaluator is not None
        self.assertEqual(tuple(context.evaluator.producers[path]), ("label",))

    def test_supports_false_filters_producer(self) -> None:
        """supports 为 False 时移除候选生产者。"""
        rule = _rule("test:no")
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: _state(rule, path)},
            rules=(rule,),
            extenders={"test:no": _No()},
        )
        BindingStage().process(context)
        assert context.evaluator is not None
        self.assertEqual(context.evaluator.producers[path], {})

    def test_supports_must_return_bool(self) -> None:
        """supports 返回值严格为 bool。"""
        rule = _rule("test:bad")
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: _state(rule, path)},
            rules=(rule,),
            extenders={"test:bad": _BadSupports()},
        )
        with self.assertRaisesRegex(PipelineError, "适用范围判断失败"):
            BindingStage().process(context)

    def test_supports_failure_wrapped(self) -> None:
        """supports 抛错转为 PipelineError 并带文件与能力名。"""
        rule = _rule("test:raising")
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: _state(rule, path)},
            rules=(rule,),
            extenders={"test:raising": _RaisingSupports()},
        )
        with self.assertRaisesRegex(PipelineError, "适用范围判断失败"):
            BindingStage().process(context)

    def test_missing_extender_instance_rejected(self) -> None:
        """规则引用的能力必须有运行实例。"""
        rule = _rule("test:pass")
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: _state(rule, path)},
            rules=(rule,),
            extenders={},
        )
        with self.assertRaisesRegex(PipelineError, "缺少拓展运行实例"):
            BindingStage().process(context)

    def test_non_extender_instance_rejected(self) -> None:
        """运行实例必须是 Extender。"""
        rule = _rule("test:pass")
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: _state(rule, path)},
            rules=(rule,),
            extenders={"test:pass": object()},
        )
        with self.assertRaisesRegex(PipelineError, "必须是 Extender"):
            BindingStage().process(context)

    def test_port_mismatch_rejected(self) -> None:
        """运行实例的输出端口必须覆盖规则声明。"""
        rule = _rule("test:pass")
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: _state(rule, path)},
            rules=(rule,),
            extenders={"test:pass": _Other()},
        )
        with self.assertRaisesRegex(PipelineError, "端口不匹配"):
            BindingStage().process(context)

    def test_double_binding_rejected(self) -> None:
        """同一批次不能重复绑定。"""
        rule = _rule("test:pass")
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: _state(rule, path)},
            rules=(rule,),
            extenders={"test:pass": _Pass()},
            evaluator=Evaluator({}, extenders={}, producers={}),
        )
        with self.assertRaisesRegex(PipelineError, "已完成来源绑定"):
            BindingStage().process(context)

    def test_missing_match_rejected(self) -> None:
        """未匹配且没有错误时违反阶段顺序。"""
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: FileState(path=path)},
            rules=(),
        )
        with self.assertRaisesRegex(PipelineError, "尚未完成匹配"):
            BindingStage().process(context)

    def test_error_file_is_skipped(self) -> None:
        """已有错误的成员不参与绑定。"""
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={
                path: FileState(
                    path=path,
                    error=FileError("matching", ValueError("x")),
                )
            },
            rules=(),
        )
        BindingStage().process(context)
        assert context.evaluator is not None
        self.assertEqual(context.evaluator.files, {})

    def test_missing_group_rejected(self) -> None:
        """未分组时违反阶段顺序。"""
        rule = _rule("test:pass")
        path = Path.cwd() / "a.txt"
        context = PipelineContext(
            files={path: _state(rule, path, group=())},
            rules=(rule,),
            extenders={"test:pass": _Pass()},
        )
        with self.assertRaisesRegex(PipelineError, "尚未完成分组"):
            BindingStage().process(context)

    def test_invalid_capture_name_rejected(self) -> None:
        """捕获名必须是普通标识符。"""
        rule = _rule("test:pass")
        path = Path.cwd() / "a.txt"
        state = FileState(
            path=path,
            rule=rule,
            parse=rule.parse[0],
            captures={"a-b": _value("A")},
            group=(path,),
        )
        context = PipelineContext(
            files={path: state},
            rules=(rule,),
            extenders={"test:pass": _Pass()},
        )
        with self.assertRaisesRegex(PipelineError, "普通词段"):
            BindingStage().process(context)


if __name__ == "__main__":
    unittest.main()
