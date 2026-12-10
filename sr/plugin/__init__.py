"""插件 ABI：静态接口、运行契约与目录端口。

本包独立于求值内核；插件作者与插件发现都只依赖这里。
"""

from sr.plugin.catalog import PluginCatalog
from sr.plugin.contract import Plugin, PluginContext, PluginResult, Violation
from sr.plugin.field import FieldType
from sr.plugin.manifest import OptionSpec, PluginManifest, Port

__all__ = [
    "FieldType",
    "OptionSpec",
    "Plugin",
    "PluginCatalog",
    "PluginContext",
    "PluginManifest",
    "PluginResult",
    "Port",
    "Violation",
]
