"""插件领域、能力注册和批次实例创建。"""

import unittest
from collections.abc import Mapping
from types import MappingProxyType
from unittest.mock import patch

from sr.adapters.legacy.plugins.catalog import Domain, PluginCatalog
from sr.adapters.legacy.plugins.resources import ExtenderResources
from sr.core.contracts.extender import Extender
from sr.core.contracts.system import SystemField
from sr.core.contracts.values import SystemValue, TokenValue


class _Echo(Extender):
    """原样返回输入的能力。"""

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
        """返回输入值。"""
        return {"value": input_values["value"]}


class _Abstract(Extender):
    """没有实现 extend 的抽象能力。"""

    name = "abstract"
    input_ports = ()
    output_ports = ()


class _Http(Extender):
    """需要 HTTP 资源的能力。"""

    name = "http"
    input_ports = ()
    output_ports = ()
    required_resources = ("http",)

    def __init__(self, http: object) -> None:
        """保存资源。"""
        self.http = http

    @classmethod
    def create(cls, *, resources: Mapping[str, object]) -> "_Http":
        """从资源创建实例。"""
        return cls(resources["http"])

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """不返回输出。"""
        return {}


class _WrongInstance(Extender):
    """名称与声明不一致的实例。"""

    name = "wrong"
    input_ports = ()
    output_ports = ()

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """不返回输出。"""
        return {}


class _BadCreate(Extender):
    """创建错误实例的能力。"""

    name = "bad-create"
    input_ports = ()
    output_ports = ()

    @classmethod
    def create(cls, *, resources: Mapping[str, object]) -> Extender:
        """返回错误实例。"""
        return _WrongInstance()

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """不返回输出。"""
        return {}


class _NotExtenderCreate(Extender):
    """创建非 Extender 的能力。"""

    name = "not-extender"
    input_ports = ()
    output_ports = ()

    @classmethod
    def create(cls, *, resources: Mapping[str, object]) -> object:
        """返回非 Extender。"""
        return object()

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """不返回输出。"""
        return {}


class DomainTest(unittest.TestCase):
    """验证领域声明。"""

    def test_valid_domain(self) -> None:
        """合法领域保存能力元组。"""
        domain = Domain("d", (_Echo,))
        self.assertEqual(domain.name, "d")
        self.assertEqual(domain.extenders, (_Echo,))

    def test_invalid_domain_names_rejected(self) -> None:
        """领域名不能为空或包含冒号。"""
        for name in ("", "   ", "a:b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                Domain(name)


class PluginCatalogTest(unittest.TestCase):
    """验证能力注册和实例创建。"""

    def _catalog(self, *types: type[Extender]) -> PluginCatalog:
        """构造包含给定能力的目录。"""
        return PluginCatalog(
            (Domain("test", types),),
            resources=ExtenderResources(),
        )

    def test_registers_qualified_names(self) -> None:
        """能力以 领域:名称 登记。"""
        catalog = self._catalog(_Echo)
        self.assertEqual(tuple(catalog.extenders), ("test:echo",))
        self.assertIsInstance(catalog.extenders, MappingProxyType)

    def test_duplicate_domain_rejected(self) -> None:
        """领域名不能重复。"""
        with self.assertRaisesRegex(ValueError, "重复领域"):
            PluginCatalog(
                (Domain("d"), Domain("d")),
                resources=ExtenderResources(),
            )

    def test_non_domain_rejected(self) -> None:
        """领域入口必须是 Domain。"""
        with self.assertRaisesRegex(TypeError, "领域入口必须是 Domain"):
            PluginCatalog((object(),), resources=ExtenderResources())

    def test_duplicate_capability_rejected(self) -> None:
        """同一领域内能力名不能重复。"""
        with self.assertRaisesRegex(ValueError, "重复能力"):
            self._catalog(_Echo, _Echo)

    def test_capability_must_be_concrete_extender(self) -> None:
        """能力必须是具体的 Extender 子类。"""
        for implementation in (object, _Abstract):
            with (
                self.subTest(implementation=implementation),
                self.assertRaises(TypeError),
            ):
                self._catalog(implementation)

    def test_invalid_capability_name_rejected(self) -> None:
        """能力短名称不能为空或包含冒号。"""
        for name in ("", "a:b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self._catalog(self._named(name))

    def test_invalid_ports_rejected(self) -> None:
        """端口必须是非空且不重复的字符串元组。"""
        for ports in (["value"], ("",), ("value", "value"), (1,)):
            with (
                self.subTest(ports=ports),
                self.assertRaisesRegex(ValueError, "input_ports"),
            ):
                self._catalog(self._with_ports(ports))

    def test_invalid_system_bindings_rejected(self) -> None:
        """系统字段绑定必须是合法标识符。"""
        with self.assertRaisesRegex(ValueError, "合法标识符"):
            self._catalog(self._with_system_bindings({"a-b": SystemField.FILE_PATH}))

    def test_invalid_required_resources_rejected(self) -> None:
        """资源声明只能是 http/media 且不重复。"""
        for resources in (("ftp",), ("http", "http")):
            with (
                self.subTest(resources=resources),
                self.assertRaisesRegex(ValueError, "required_resources"),
            ):
                self._catalog(self._with_resources(resources))

    def test_create_batch_deduplicates(self) -> None:
        """重复能力名只创建一个实例。"""
        catalog = self._catalog(_Echo)
        instances = catalog.create_batch(("test:echo", "test:echo"))
        self.assertEqual(tuple(instances), ("test:echo",))
        self.assertIsInstance(instances["test:echo"], _Echo)

    def test_create_batch_unknown_rejected(self) -> None:
        """未知能力名报错。"""
        with self.assertRaisesRegex(ValueError, "未知拓展"):
            self._catalog(_Echo).create_batch(("test:missing",))

    def test_create_batch_missing_resource_rejected(self) -> None:
        """所需资源未配置时报错。"""
        with self.assertRaisesRegex(ValueError, "能力资源未配置"):
            self._catalog(_Http).create_batch(("test:http",))

    def test_create_batch_instance_mismatch_rejected(self) -> None:
        """实例名称或端口与声明不一致时报错。"""
        with self.assertRaisesRegex(ValueError, "名称或端口与声明不一致"):
            self._catalog(_BadCreate).create_batch(("test:bad-create",))

    def test_create_batch_non_extender_rejected(self) -> None:
        """创建结果必须是 Extender。"""
        with self.assertRaisesRegex(TypeError, "必须返回 Extender"):
            self._catalog(_NotExtenderCreate).create_batch(("test:not-extender",))

    def test_discover_includes_entry_points(self) -> None:
        """入口点发现的领域追加在直接领域之后。"""

        class _Entry:
            name = "remote"
            value = "remote.module"

            def load(self):
                return Domain("remote", (_Echo,))

        with patch(
            "sr.adapters.legacy.plugins.catalog.entry_points", return_value=(_Entry(),)
        ):
            catalog = PluginCatalog.discover(
                (Domain("local", (_Echo,)),),
                resources=ExtenderResources(),
            )
        self.assertIn("local:echo", catalog.extenders)
        self.assertIn("remote:echo", catalog.extenders)

    def test_discover_rejects_non_domain_entry(self) -> None:
        """入口点必须返回 Domain。"""

        class _Entry:
            name = "bad"
            value = "bad.module"

            def load(self):
                return object()

        with (
            patch(
                "sr.adapters.legacy.plugins.catalog.entry_points",
                return_value=(_Entry(),),
            ),
            self.assertRaisesRegex(TypeError, "必须提供 Domain"),
        ):
            PluginCatalog.discover(resources=ExtenderResources())

    def test_discover_rejects_duplicate_domain(self) -> None:
        """入口点不能重复直接提供的领域。"""

        class _Entry:
            name = "same"
            value = "same.module"

            def load(self):
                return Domain("same")

        with (
            patch(
                "sr.adapters.legacy.plugins.catalog.entry_points",
                return_value=(_Entry(),),
            ),
            self.assertRaisesRegex(ValueError, "重复领域"),
        ):
            PluginCatalog.discover(
                (Domain("same", (_Echo,)),),
                resources=ExtenderResources(),
            )

    @staticmethod
    def _named(name: str) -> type[Extender]:
        """构造指定名称的能力类。"""
        return type("Named", (_Echo,), {"name": name})

    @staticmethod
    def _with_ports(ports: tuple) -> type[Extender]:
        """构造指定输入端口的能力类。"""
        return type("Ports", (_Echo,), {"input_ports": ports})

    @staticmethod
    def _with_system_bindings(
        bindings: Mapping[str, SystemField],
    ) -> type[Extender]:
        """构造指定系统绑定的能力类。"""
        return type("Bindings", (_Echo,), {"system_bindings": bindings})

    @staticmethod
    def _with_resources(resources: tuple[str, ...]) -> type[Extender]:
        """构造指定资源声明的能力类。"""
        return type("Resources", (_Echo,), {"required_resources": resources})


if __name__ == "__main__":
    unittest.main()
