"""内置拓展、端口校验和输出加工。来源：docs/rule-reference.md#扩展。"""

import unittest
from collections.abc import Mapping
from types import MappingProxyType

from sr.core.compilation.extension import Extension
from sr.core.compilation.token import Token
from sr.core.contracts.extender import Extender
from sr.core.contracts.values import SystemValue, TokenValue
from sr.core.strategies.extenders.lookup import Lookup
from sr.core.strategies.extenders.map import Map
from tests.support.compilers import extension_compiler


def _token_value(value: str) -> TokenValue:
    """构造只有计算值的测试词段。"""
    return TokenValue(value=value, raw=value, operations=())


class _Echo(Extender):
    """原样返回输入的测试能力。"""

    name = "echo"
    input_ports = ("value",)
    output_ports = ("value",)

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """返回与输入等值的字段。"""
        source = input_values["value"]
        return {"value": _token_value(source.value)}


class _Pair(Extender):
    """返回两个输出端口的测试能力。"""

    name = "pair"
    input_ports = ("value",)
    output_ports = ("a", "b")

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """返回两个输出字段。"""
        return {"a": _token_value("a"), "b": _token_value("b")}


class _Broken(Extender):
    """缺少声明输出的测试能力。"""

    name = "broken"
    input_ports = ("value",)
    output_ports = ("value",)

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """故意不返回输出端口。"""
        return {}


class _WrongType(Extender):
    """输出不是 TokenValue 的测试能力。"""

    name = "wrong"
    input_ports = ("value",)
    output_ports = ("value",)

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """返回错误类型。"""
        return {"value": "text"}


_REGISTRY = {
    "test:echo": _Echo,
    "test:pair": _Pair,
    "test:broken": _Broken,
    "test:wrong": _WrongType,
}
_EXTENSIONS = extension_compiler(_REGISTRY)


class MapTest(unittest.TestCase):
    """验证 map 原样传递输入。"""

    def test_map_returns_input_value(self) -> None:
        """map 不改变值。"""
        result = Map().extend({"value": _token_value("Tag")}, {}, options={})
        self.assertEqual(result["value"].value, "Tag")
        self.assertEqual(result["value"].raw, "Tag")


class LookupTest(unittest.TestCase):
    """验证 lookup 的别名表、冲突和未命中。"""

    def _lookup(self, value: str, options: Mapping[str, object]) -> TokenValue:
        """执行一次 lookup 并返回输出。"""
        result = Lookup().extend({"value": _token_value(value)}, {}, options=options)
        return result["value"]

    def test_alias_maps_to_target(self) -> None:
        """别名命中时返回目标值并保留原始文本。"""
        output = self._lookup("a", {"reviewed": ["a", "a1"], "draft": ["b", "b1"]})
        self.assertEqual(output.value, "reviewed")
        self.assertEqual(output.raw, "a")

    def test_target_must_be_listed_explicitly(self) -> None:
        """目标文本不会自动成为自己的别名。"""
        with self.assertRaisesRegex(ValueError, "映射未命中"):
            self._lookup("reviewed", {"reviewed": ["a"]})

    def test_lookup_is_not_recursive(self) -> None:
        """一次查表后不继续替换。"""
        output = self._lookup("a", {"reviewed": ["draft"], "draft": ["a"]})
        self.assertEqual(output.value, "draft")

    def test_duplicate_alias_within_target_allowed(self) -> None:
        """同一目标内允许重复别名。"""
        output = self._lookup("a", {"reviewed": ["a", "a"]})
        self.assertEqual(output.value, "reviewed")

    def test_empty_options_rejected(self) -> None:
        """options 不能为空。"""
        with self.assertRaisesRegex(ValueError, "不能为空"):
            self._lookup("a", {})

    def test_empty_target_rejected(self) -> None:
        """目标必须是非空字符串。"""
        with self.assertRaisesRegex(ValueError, "目标必须是非空字符串"):
            self._lookup("a", {"": ["a"]})

    def test_non_list_aliases_rejected(self) -> None:
        """别名必须是列表或元组。"""
        with self.assertRaisesRegex(ValueError, "别名必须是非空列表"):
            self._lookup("a", {"reviewed": "a"})

    def test_empty_aliases_rejected(self) -> None:
        """别名列表不能为空。"""
        with self.assertRaisesRegex(ValueError, "别名必须是非空列表"):
            self._lookup("a", {"reviewed": []})

    def test_empty_alias_rejected(self) -> None:
        """别名必须是非空字符串。"""
        with self.assertRaisesRegex(ValueError, "别名必须是非空字符串"):
            self._lookup("a", {"reviewed": [""]})

    def test_alias_conflict_rejected(self) -> None:
        """同一别名不能指向两个目标。"""
        with self.assertRaisesRegex(ValueError, "同时属于"):
            self._lookup("a", {"reviewed": ["a"], "draft": ["a"]})


class ExtensionTest(unittest.TestCase):
    """验证扩展端口校验、选项冻结和输出加工。"""

    def test_unknown_extender_rejected(self) -> None:
        """未知能力名在编译期失败。"""
        with self.assertRaisesRegex(ValueError, "未知拓展"):
            _EXTENSIONS.compile(
                Extension(
                    name="test:missing",
                    inputs={"value": Token("title")},
                    outputs={"value": "label"},
                )
            )

    def test_missing_input_port_rejected(self) -> None:
        """输入端口必须完整绑定。"""
        with self.assertRaisesRegex(ValueError, "输入端口"):
            _EXTENSIONS.compile(
                Extension(
                    name="test:echo",
                    inputs={},
                    outputs={"value": "label"},
                )
            )

    def test_unknown_output_port_rejected(self) -> None:
        """输出端口必须存在于能力声明中。"""
        with self.assertRaisesRegex(ValueError, "输出端口"):
            _EXTENSIONS.compile(
                Extension(
                    name="test:echo",
                    inputs={"value": Token("title")},
                    outputs={"other": "label"},
                )
            )

    def test_duplicate_output_token_rejected(self) -> None:
        """多个输出端口不能绑定同一字段名。"""
        with self.assertRaisesRegex(ValueError, "不能重复"):
            _EXTENSIONS.compile(
                Extension(
                    name="test:pair",
                    inputs={"value": Token("title")},
                    outputs={"a": "label", "b": "label"},
                )
            )

    def test_options_are_frozen_recursively(self) -> None:
        """选项中的列表和映射递归转为不可变对象。"""
        compiled = _EXTENSIONS.compile(
            Extension(
                name="test:echo",
                inputs={"value": Token("title")},
                outputs={"value": "label"},
                options={"nested": [1, {"a": 2}]},
            )
        )
        nested = compiled.options["nested"]
        self.assertIsInstance(nested, tuple)
        self.assertIsInstance(nested[1], MappingProxyType)

    def test_execute_applies_input_and_output_transforms(self) -> None:
        """输入加工在调用前执行，输出加工在返回后执行。"""
        compiled = _EXTENSIONS.compile(
            Extension(
                name="test:echo",
                inputs={"value": Token("title:lower")},
                outputs={"value": Token("label:upper")},
            )
        )
        result = compiled.execute(
            {"title": _token_value("AbC")},
            _Echo(),
            {},
        )
        self.assertEqual(result["label"].value, "ABC")
        self.assertEqual(result["label"].raw, "abc")
        self.assertEqual(
            [cleaner.name for cleaner in result["label"].operations], ["upper"]
        )

    def test_missing_output_port_rejected_at_runtime(self) -> None:
        """能力没有返回声明输出时执行失败。"""
        compiled = _EXTENSIONS.compile(
            Extension(
                name="test:broken",
                inputs={"value": Token("title")},
                outputs={"value": "label"},
            )
        )
        with self.assertRaisesRegex(ValueError, "输出端口与声明不一致"):
            compiled.execute({"title": _token_value("A")}, _Broken(), {})

    def test_non_token_output_rejected(self) -> None:
        """能力返回非 TokenValue 时执行失败。"""
        compiled = _EXTENSIONS.compile(
            Extension(
                name="test:wrong",
                inputs={"value": Token("title")},
                outputs={"value": "label"},
            )
        )
        with self.assertRaisesRegex(TypeError, "必须是 TokenValue"):
            compiled.execute({"title": _token_value("A")}, _WrongType(), {})


if __name__ == "__main__":
    unittest.main()
