"""公共字段空间与端口绑定；插件契约已迁至 sr.plugin。"""

from sr.kernel.space.binding import Bindings, PluginBinding, PortBinding
from sr.kernel.space.field import (
    FieldPolicy,
    FieldSpace,
    FieldSpec,
    FieldStage,
    FieldType,
)
from sr.plugin import (
    OptionSpec,
    Plugin,
    PluginCatalog,
    PluginContext,
    PluginManifest,
    PluginResult,
    Port,
    Violation,
)

__all__ = [
    "Bindings",
    "FieldPolicy",
    "FieldSpace",
    "FieldSpec",
    "FieldStage",
    "FieldType",
    "OptionSpec",
    "Plugin",
    "PluginBinding",
    "PluginCatalog",
    "PluginContext",
    "PluginManifest",
    "PluginResult",
    "Port",
    "PortBinding",
    "Violation",
]
