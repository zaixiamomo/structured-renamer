"""插件发现与实例化端口。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from sr.plugin.contract import Plugin
from sr.plugin.manifest import PluginManifest


class PluginCatalog(Protocol):
    """按插件清单创建实例；不参与规则绑定。"""

    def manifest(self, name: str) -> PluginManifest:
        """返回插件命名空间的静态接口。"""
        ...

    def create(self, name: str, *, options: Mapping[str, object]) -> Plugin:
        """按插件名和实例选项创建一次运行使用的插件实例。"""
        ...
