"""插件资源和批次 HTTPS 客户端复用。"""

import unittest
from collections.abc import Mapping

from sr.adapters.legacy.plugins.resources import (
    BatchHttpClient,
    ExtenderResources,
    check_required_resources,
)


class _Http:
    """实现 HTTP 契约的测试资源。"""

    def post_json(self, url: str, *, payload: Mapping[str, object]) -> object:
        """返回空对象。"""
        return {}


class _BatchHttp(_Http):
    """支持按批次复用的 HTTP 资源。"""

    def new_batch(self) -> _Http:
        """返回新实例。"""
        return _Http()


class _Media:
    """实现媒体探测契约的测试资源。"""

    def probe(self, path: str) -> object:
        """返回空对象。"""
        return {}


class ResourcesTest(unittest.TestCase):
    """验证资源选择和批次复制。"""

    def test_select_empty(self) -> None:
        """没有资源需求时返回空映射。"""
        selected = ExtenderResources().select(())
        self.assertEqual(dict(selected), {})

    def test_select_returns_declared_resources(self) -> None:
        """按名称选出已配置资源。"""
        http = _Http()
        resources = ExtenderResources(http=http, media=_Media())
        selected = resources.select(("http", "media"))
        self.assertIs(selected["http"], http)
        self.assertIsInstance(selected["media"], _Media)

    def test_select_missing_resource_rejected(self) -> None:
        """未配置的资源报错。"""
        with self.assertRaisesRegex(ValueError, "能力资源未配置"):
            ExtenderResources().select(("http",))

    def test_check_required_resources(self) -> None:
        """资源声明必须是唯一 http/media 元组。"""
        check_required_resources(("http", "media"))
        for names in (["http"], ("ftp",), ("http", "http")):
            with (
                self.subTest(names=names),
                self.assertRaisesRegex(ValueError, "required_resources"),
            ):
                check_required_resources(names)

    def test_for_batch_reuses_or_copies_http(self) -> None:
        """支持 new_batch 的 HTTP 资源按批复用，否则保持自身。"""
        batch_http = _BatchHttp()
        resources = ExtenderResources(http=batch_http)
        prepared = resources.for_batch()
        self.assertIsNot(prepared.http, batch_http)
        plain = ExtenderResources(http=_Http())
        self.assertIs(plain.for_batch(), plain)

    def test_batch_http_protocol_detection(self) -> None:
        """运行时协议只匹配带 new_batch 的客户端。"""
        self.assertIsInstance(_BatchHttp(), BatchHttpClient)
        self.assertNotIsInstance(_Http(), BatchHttpClient)


if __name__ == "__main__":
    unittest.main()
