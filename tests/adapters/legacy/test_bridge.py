"""旧 Extender 到新内核 Plugin 的桥接契约。"""

import unittest
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from sr.adapters.legacy import ExtenderCatalog
from sr.adapters.legacy.plugins import Domain, ExtenderResources, PluginCatalog
from sr.core.contracts.extender import Extender
from sr.core.contracts.system import SystemField
from sr.core.contracts.values import SystemValue, TokenValue
from sr.plugin import PluginContext


class _SystemEcho(Extender):
    """把输入值与系统字段拼接后输出。"""

    name = "system_echo"
    input_ports = ("value",)
    output_ports = ("value",)
    system_bindings = MappingProxyType(
        {
            "suffix": SystemField.FILE_SUFFIX,
            "members": SystemField.GROUP_MEMBERS,
            "rule": SystemField.RULE_NAME,
            "name": SystemField.FILE_NAME,
        }
    )

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """拼接输入、后缀、组成员数、规则名和文件名。"""
        value = (
            f"{input_values['value'].value}|{system_values['suffix']}|"
            f"{len(system_values['members'])}|{system_values['rule']}|"
            f"{system_values['name']}"
        )
        return {"value": TokenValue(value=value, raw=value, operations=())}


class _FakeHttp:
    """返回固定 JSON 的测试 HTTP 客户端。"""

    def post_json(self, url: str, *, payload: Mapping[str, object]) -> object:
        """按 payload 返回远程值。"""
        return {"value": f"remote-{payload['value']}"}


class _ResourceEcho(Extender):
    """需要 HTTP 资源并把输入发给远程的测试插件。"""

    name = "resource_echo"
    input_ports = ("value",)
    output_ports = ("value",)
    required_resources = ("http",)

    def __init__(self, http: _FakeHttp) -> None:
        """保存注入的 HTTP 客户端。"""
        self._http = http

    @classmethod
    def create(cls, *, resources: Mapping[str, object]) -> "_ResourceEcho":
        """从资源表取出 HTTP 客户端。"""
        http = resources["http"]
        assert isinstance(http, _FakeHttp)
        return cls(http)

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """把本地输入发送到远程并返回结果。"""
        source = input_values["value"].value
        response = self._http.post_json(
            "https://example.test", payload={"value": source}
        )
        assert isinstance(response, Mapping)
        value = str(response["value"])
        return {"value": TokenValue(value=value, raw=value, operations=())}


class ExtenderBridgeTest(unittest.TestCase):
    """验证系统字段和端口名解析。"""

    def test_system_values_come_from_plugin_context(self) -> None:
        """系统绑定按当前文件、组和规则名读取。"""
        catalog = PluginCatalog(
            (Domain(name="test", extenders=(_SystemEcho,)),),
            resources=ExtenderResources(),
        )
        bridge = ExtenderCatalog(catalog)
        plugin = bridge.create("system_echo", options={})
        root = Path.cwd()
        first = root / "First.mkv"
        second = root / "Second.mkv"
        context = PluginContext(
            path=first,
            suffix=".mkv",
            group=(first, second),
            metadata={"rule_name": "demo"},
        )
        self.assertTrue(plugin.supports(context))
        result = plugin.run({"value": "input"}, {}, context)
        self.assertEqual(result.outputs["value"], "input|.mkv|2|demo|First.mkv")

    def test_required_resources_are_injected(self) -> None:
        """需要外部资源的旧能力通过旧目录创建并使用资源。"""
        catalog = PluginCatalog(
            (Domain(name="test", extenders=(_ResourceEcho,)),),
            resources=ExtenderResources(http=_FakeHttp()),
        )
        bridge = ExtenderCatalog(catalog)
        plugin = bridge.create("resource_echo", options={})
        context = PluginContext(path=Path.cwd() / "A.txt", suffix=".txt")
        result = plugin.run({"value": "input"}, {}, context)
        self.assertEqual(result.outputs["value"], "remote-input")


if __name__ == "__main__":
    unittest.main()
