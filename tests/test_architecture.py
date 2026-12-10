"""分层依赖护栏：用 import 图验证模块边界没有被绕过。"""

import unittest

from tests.support.imports import cycles, graph, modules, runtime_imports

# 模块前缀 -> 禁止依赖的前缀
RULES = {
    "sr.application": ("sr.adapters", "sr.cli", "sr.core", "sr.kernel"),
    "sr.kernel": ("sr.adapters", "sr.application", "sr.cli", "sr.core"),
    "sr.core": ("sr.adapters", "sr.application", "sr.cli", "sr.kernel"),
    "sr.cli": ("sr.adapters", "sr.core", "sr.kernel"),
    "sr.plugin": (
        "sr.adapters",
        "sr.application",
        "sr.cli",
        "sr.core",
        "sr.kernel",
        "sr.model",
    ),
    "sr.model": (
        "sr.adapters",
        "sr.application",
        "sr.cli",
        "sr.core",
        "sr.kernel",
        "sr.plugin",
    ),
    "sr.configuration": ("sr.core", "sr.kernel"),
}

# 迁移期允许旧内核循环；删除 core 时一并删除此豁免与 core-only 用例。
LEGACY_CYCLE_PREFIX = ("sr.core",)

# 除 core 自身外，允许 import sr.core 的文件数上限；只许减小。
LEGACY_SURFACE_LIMIT = 8


def _matches(module: str, prefix: str) -> bool:
    """判断模块是否属于某个层。"""
    return module == prefix or module.startswith(prefix + ".")


class LayeringTest(unittest.TestCase):
    """断言各层的 import 方向与循环依赖。"""

    def test_dependency_direction(self) -> None:
        """逐条检查禁止的依赖方向。"""
        violations: list[str] = []
        for item in modules():
            for layer, forbidden in RULES.items():
                if not _matches(item.name, layer):
                    continue
                for target in sorted(runtime_imports(item.path)):
                    for prefix in forbidden:
                        if _matches(target, prefix):
                            violations.append(
                                f"{item.name} -> {target}（{layer} 禁止依赖 {prefix}）"
                            )
        self.assertEqual([], violations, "\n".join(violations))

    def test_runtime_cycles(self) -> None:
        """除旧内核外不允许运行时循环依赖。"""
        found = [
            component
            for component in cycles(graph())
            if not all(module.startswith(LEGACY_CYCLE_PREFIX) for module in component)
        ]
        self.assertEqual(
            (),
            tuple(found),
            "\n".join(" ↔ ".join(component) for component in found),
        )

    def test_legacy_surface_only_shrinks(self) -> None:
        """统计仍在 import 旧内核的文件数，只许减少。"""
        surface = [
            item.name
            for item in modules()
            if not item.name.startswith("sr.core")
            and any(
                target.startswith("sr.core") for target in runtime_imports(item.path)
            )
        ]
        self.assertLessEqual(
            len(surface),
            LEGACY_SURFACE_LIMIT,
            f"新增了旧内核依赖：{sorted(surface)}",
        )
