"""旧内核的适配器；删除 core 时整目录移除。"""

from sr.adapters.legacy.bridge import ExtenderCatalog, ExtenderPlugin
from sr.adapters.legacy.engine import ExtenderProvider, LegacyEngine
from sr.adapters.legacy.format_codec import FormatCodec
from sr.adapters.legacy.json_codec import JsonCodec
from sr.adapters.legacy.yaml_codec import YamlCodec

__all__ = [
    "ExtenderCatalog",
    "ExtenderPlugin",
    "ExtenderProvider",
    "FormatCodec",
    "JsonCodec",
    "LegacyEngine",
    "YamlCodec",
]
