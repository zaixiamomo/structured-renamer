"""求值器的来源优先级、借用、冲突和循环。来源：docs/core-architecture.md#求值器。"""

import unittest
from collections.abc import Mapping
from pathlib import Path

from sr.core.compilation.extension import Extension
from sr.core.compilation.token import Token
from sr.core.contracts.extender import Extender
from sr.core.contracts.values import SystemValue, TokenValue
from sr.core.resolution.fact import Fact
from sr.core.runtime.evaluator import BorrowError, Evaluator
from sr.core.runtime.state import FileState
from tests.support.compilers import extension_compiler
from tests.support.harness import compile_rule


def _value(text: str) -> TokenValue:
    """构造只有计算值的测试词段。"""
    return TokenValue(value=text, raw=text, operations=())


class _Pass(Extender):
    """原样返回单个输入的测试能力。"""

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


class _PassPair(Extender):
    """把同一个输入送到两个输出端口的测试能力。"""

    name = "pair"
    input_ports = ("value",)
    output_ports = ("x", "y")

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """返回两个相同输入。"""
        source = input_values["value"]
        return {"x": source, "y": source}


class _CountingBoom(Extender):
    """记录调用次数并总是失败的测试能力。"""

    name = "boom"
    input_ports = ("value",)
    output_ports = ("value",)

    def __init__(self) -> None:
        """初始化调用计数。"""
        self.calls = 0

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """记录调用并失败。"""
        self.calls += 1
        raise ValueError("boom")


_REGISTRY = {
    "test:pass": _Pass,
    "test:pair": _PassPair,
    "test:boom": _CountingBoom,
}


_RULE = compile_rule(
    """
name: evaluator
parse:
  - template: "{title}"
render:
  - template: "{title}"
"""
)


def _state(
    path: Path,
    *,
    group: tuple[Path, ...] = (),
    captures: dict[str, TokenValue] | None = None,
) -> FileState:
    """构造带匹配信息的文件快照。"""
    return FileState(
        path=path,
        rule=_RULE,
        parse=_RULE.parse[0],
        captures=captures or {},
        group=group,
    )


def _extension(
    name: str,
    inputs: dict[str, str],
    outputs: dict[str, str],
) -> Extension:
    """构造测试扩展声明。"""
    return Extension(
        name=name,
        inputs={port: Token(expression) for port, expression in inputs.items()},
        outputs={port: Token(expression) for port, expression in outputs.items()},
    )


def _compile_extension(
    name: str,
    inputs: dict[str, str],
    outputs: dict[str, str],
):
    """编译测试扩展。"""
    return extension_compiler(_REGISTRY).compile(_extension(name, inputs, outputs))


class EvaluatorSourceTest(unittest.TestCase):
    """验证来源优先级和人工事实。"""

    def test_capture_and_producer_are_both_reachable(self) -> None:
        """捕获与生产者都能作为字段来源。"""
        path = Path.cwd() / "a.txt"
        state = _state(path, captures={"title": _value("Cap")})
        node = _compile_extension(
            "test:pass",
            {"value": "title"},
            {"value": "label"},
        )
        evaluator = Evaluator(
            {path: state},
            extenders={"test:pass": _Pass()},
            producers={path: {"label": (node,)}},
        )
        self.assertEqual(evaluator.require(path, "title").value, "Cap")
        self.assertEqual(evaluator.require(path, "label").value, "Cap")

    def test_manual_fact_overrides_producer(self) -> None:
        """人工事实优先于扩展输出。"""
        path = Path.cwd() / "a.txt"
        state = _state(path, captures={"title": _value("Cap")})
        node = _compile_extension(
            "test:pass",
            {"value": "title"},
            {"value": "label"},
        )
        evaluator = Evaluator(
            {path: state},
            extenders={"test:pass": _Pass()},
            producers={path: {"label": (node,)}},
            manual_facts=(
                Fact(subject=str(path), field="label", value="Human", source="human"),
            ),
        )
        self.assertEqual(evaluator.require(path, "label").value, "Human")

    def test_resolved_value_wins_over_everything(self) -> None:
        """判定值写回后优先于人工事实和捕获。"""
        path = Path.cwd() / "a.txt"
        state = _state(path, captures={"title": _value("Cap")})
        evaluator = Evaluator(
            {path: state},
            extenders={},
            producers={path: {}},
            manual_facts=(
                Fact(subject=str(path), field="title", value="Human", source="human"),
            ),
        )
        evaluator.set_resolved(path, "title", _value("Resolved"))
        self.assertEqual(evaluator.require(path, "title").value, "Resolved")

    def test_conflicting_manual_facts_rejected(self) -> None:
        """同一字段的人工事实不一致时报错。"""
        path = Path.cwd() / "a.txt"
        state = _state(path)
        evaluator = Evaluator(
            {path: state},
            extenders={},
            producers={path: {}},
            manual_facts=(
                Fact(subject=str(path), field="title", value="A", source="human"),
                Fact(subject=str(path), field="title", value="B", source="other"),
            ),
        )
        with self.assertRaisesRegex(ValueError, "持久事实冲突"):
            evaluator.require(path, "title")

    def test_missing_source_raises_key_error(self) -> None:
        """没有任何来源时抛出 KeyError。"""
        path = Path.cwd() / "a.txt"
        evaluator = Evaluator(
            {path: _state(path)},
            extenders={},
            producers={path: {}},
        )
        with self.assertRaises(KeyError):
            evaluator.require(path, "title")


class EvaluatorBorrowTest(unittest.TestCase):
    """验证组内借值的成功与失败。"""

    def test_missing_field_borrows_from_group(self) -> None:
        """没有本地来源时借用同组值。"""
        first = Path.cwd() / "a.txt"
        second = Path.cwd() / "b.txt"
        members = (first, second)
        files = {
            first: _state(first, group=members, captures={"title": _value("Shared")}),
            second: _state(second, group=members),
        }
        evaluator = Evaluator(files, extenders={}, producers={first: {}, second: {}})
        self.assertTrue(evaluator.has_source(second, "title"))
        self.assertEqual(evaluator.require(second, "title").value, "Shared")

    def test_conflicting_group_values_rejected(self) -> None:
        """同组多个来源值不一致时拒绝借用。"""
        first = Path.cwd() / "a.txt"
        second = Path.cwd() / "b.txt"
        third = Path.cwd() / "c.txt"
        members = (first, second, third)
        files = {
            first: _state(first, group=members, captures={"title": _value("A")}),
            second: _state(second, group=members, captures={"title": _value("B")}),
            third: _state(third, group=members),
        }
        evaluator = Evaluator(
            files,
            extenders={},
            producers={path: {} for path in members},
        )
        with self.assertRaisesRegex(ValueError, "真实来源值冲突"):
            evaluator.require(third, "title")

    def test_group_source_failure_wrapped_as_borrow_error(self) -> None:
        """组内来源求值失败时聚合为 BorrowError。"""
        first = Path.cwd() / "a.txt"
        second = Path.cwd() / "b.txt"
        node = _compile_extension(
            "test:boom",
            {"value": "seed"},
            {"value": "title"},
        )
        members = (first, second)
        files = {
            first: _state(first, group=members, captures={"seed": _value("x")}),
            second: _state(second, group=members),
        }
        evaluator = Evaluator(
            files,
            extenders={"test:boom": _CountingBoom()},
            producers={first: {"title": (node,)}, second: {}},
        )
        with self.assertRaises(BorrowError):
            evaluator.require(second, "title")

    def test_observe_group_failure_is_recorded(self) -> None:
        """观察组内来源失败时记录 failed 终态。"""
        first = Path.cwd() / "a.txt"
        second = Path.cwd() / "b.txt"
        node = _compile_extension(
            "test:boom",
            {"value": "seed"},
            {"value": "title"},
        )
        members = (first, second)
        files = {
            first: _state(first, group=members, captures={"seed": _value("x")}),
            second: _state(second, group=members),
        }
        evaluator = Evaluator(
            files,
            extenders={"test:boom": _CountingBoom()},
            producers={first: {"title": (node,)}, second: {}},
        )
        observation = evaluator.observe(second, "title")
        self.assertEqual(
            [(outcome.status, outcome.source) for outcome in observation.outcomes],
            [("failed", "group")],
        )


class EvaluatorConflictTest(unittest.TestCase):
    """验证多生产者、循环和输出冲突。"""

    def test_multiple_producers_rejected(self) -> None:
        """同一字段存在多个生产者时报错。"""
        path = Path.cwd() / "a.txt"
        first = _compile_extension("test:pass", {"value": "title"}, {"value": "label"})
        second = _compile_extension("test:pass", {"value": "title"}, {"value": "label"})
        evaluator = Evaluator(
            {path: _state(path, captures={"title": _value("A")})},
            extenders={"test:pass": _Pass()},
            producers={path: {"label": (first, second)}},
        )
        with self.assertRaises(NotImplementedError):
            evaluator.require(path, "label")

    def test_cycle_is_not_producible_and_fails(self) -> None:
        """循环依赖不能生产，执行时报拓展循环依赖。"""
        path = Path.cwd() / "a.txt"
        node_a = _compile_extension("test:pass", {"value": "b"}, {"value": "a"})
        node_b = _compile_extension("test:pass", {"value": "a"}, {"value": "b"})
        evaluator = Evaluator(
            {path: _state(path)},
            extenders={"test:pass": _Pass()},
            producers={path: {"a": (node_a,), "b": (node_b,)}},
        )
        self.assertFalse(evaluator.can_produce(path, "a"))
        with self.assertRaisesRegex(ValueError, "拓展循环依赖"):
            evaluator.require(path, "a")

    def test_output_conflict_with_previous_node_rejected(self) -> None:
        """后续节点输出与已有同名值不一致时报错。"""
        path = Path.cwd() / "a.txt"
        first = _compile_extension(
            "test:pair",
            {"value": "title"},
            {"x": "label", "y": "tag:lower"},
        )
        second = _compile_extension(
            "test:pair",
            {"value": "title"},
            {"x": "tag:upper", "y": "other"},
        )
        evaluator = Evaluator(
            {path: _state(path, captures={"title": _value("AbC")})},
            extenders={"test:pair": _PassPair()},
            producers={path: {"label": (first,), "tag": (second,)}},
        )
        self.assertEqual(evaluator.require(path, "label").value, "AbC")
        with self.assertRaisesRegex(ValueError, "与已有值冲突"):
            evaluator.require(path, "tag")


class EvaluatorObservationTest(unittest.TestCase):
    """验证观察终态和失败缓存。"""

    def test_producer_failure_is_cached(self) -> None:
        """生产者失败被记录并复用，不重复执行。"""
        path = Path.cwd() / "a.txt"
        node = _compile_extension(
            "test:boom",
            {"value": "seed"},
            {"value": "label"},
        )
        extender = _CountingBoom()
        evaluator = Evaluator(
            {path: _state(path, captures={"seed": _value("x")})},
            extenders={"test:boom": extender},
            producers={path: {"label": (node,)}},
        )
        first = evaluator.observe(path, "label")
        second = evaluator.observe(path, "label")
        self.assertEqual(first.outcomes[0].status, "failed")
        self.assertEqual(second.outcomes[0].status, "failed")
        self.assertEqual(extender.calls, 1)

    def test_capture_is_observed_as_fact(self) -> None:
        """捕获在观察结果中显示为 produced。"""
        path = Path.cwd() / "a.txt"
        evaluator = Evaluator(
            {path: _state(path, captures={"title": _value("Cap")})},
            extenders={},
            producers={path: {}},
        )
        observation = evaluator.observe(path, "title")
        self.assertEqual(observation.facts[0].source, "filename")
        self.assertEqual(observation.outcomes[0].status, "produced")

    def test_absent_field_is_observed_as_missing(self) -> None:
        """没有任何来源的字段产生 missing 终态。"""
        path = Path.cwd() / "a.txt"
        evaluator = Evaluator(
            {path: _state(path)},
            extenders={},
            producers={path: {}},
        )
        observation = evaluator.observe(path, "title")
        self.assertEqual(observation.outcomes[0].status, "missing")


if __name__ == "__main__":
    unittest.main()
