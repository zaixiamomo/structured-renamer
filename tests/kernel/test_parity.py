"""新旧引擎在现有语料与内置插件上的差分测试。"""

import unittest
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType

import yaml

from sr.adapters.kernel import KernelCodec, KernelEngine
from sr.adapters.legacy import ExtenderCatalog, LegacyEngine, YamlCodec
from sr.adapters.legacy.plugins import Domain, ExtenderResources, PluginCatalog
from sr.core.contracts.extender import Extender
from sr.core.contracts.system import SystemField
from sr.core.contracts.values import SystemValue, TokenValue
from sr.core.strategies.extenders import Lookup, Map
from sr.kernel import assemble_engine
from sr.model.evaluation import Blocked, Failed, Produced, Skipped, Unmatched
from tests.support.delimiters import TEST_DELIMITERS

_CORPUS = Path(__file__).parents[1] / "corpus" / "cases.yaml"

_LEGACY_LOOKUP = """
name: legacy-lookup
parse:
  - template: "{raw} - {title}"
render:
  - template: "{category}_{title}"
extensions:
  - name: builtin:lookup
    inputs:
      value: raw
    outputs:
      value: category
    options:
      TV:
        - tv
"""

_KERNEL_LOOKUP = """
name: kernel-lookup
parse:
  - template: "{raw} - {title}"
render:
  - template: "{category}_{title}"
plugins:
  lookup:
    inputs:
      value: raw
    outputs:
      value: category
    options:
      TV:
        - tv
"""

_SPECIFICITY_RULE = """
name: specificity
parse:
  - template: "{a} - {b=digits}"
  - template: "{a} - {b}"
render:
  - template: "{b}"
"""

_LEGACY_GROUP = """
name: legacy-group
parse:
  - template: "{title}"
render:
  - template: "{size}_{title}"
group:
  - token: "title:replace(' ', '')"
extensions:
  - name: test:group_size
    inputs: {}
    outputs:
      size: size
"""

_KERNEL_GROUP = """
name: kernel-group
parse:
  - template: "{title}"
render:
  - template: "{size}_{title}"
group:
  - token: "title:replace(' ', '')"
plugins:
  group_size:
    inputs: {}
    outputs:
      size: size
"""


_DATE_RULE = """
name: date
transform:
  parse: "date_format('%Y-%m-%d', '%Y')"
parse:
  - template: "{date}"
render:
  - template: "{date}"
"""

_CLASSIFIER_RULE = """
name: classifier
parse:
  - template: "{a=en} - {b}"
  - template: "{a=cn} - {b}"
  - template: "{a} - {b}"
render:
  - template: "{a}"
"""

_LEGACY_DISTANCE_GROUP = """
name: legacy-distance
parse:
  - template: "{title}"
render:
  - template: "{size}_{title}"
group:
  - token: "title:lower"
    partition: "edit_distance(1)"
extensions:
  - name: test:group_size
    inputs: {}
    outputs:
      size: size
"""

_KERNEL_DISTANCE_GROUP = """
name: kernel-distance
parse:
  - template: "{title}"
render:
  - template: "{size}_{title}"
group:
  - token: "title:lower"
    partition: "edit_distance(1)"
plugins:
  group_size:
    inputs: {}
    outputs:
      size: size
"""

_LEGACY_EXTENSIONS = """
name: legacy-extensions
parse:
  - template: "{raw} - {title}"
render:
  - template: "{category}_{title}"
extensions:
  - name: builtin:lookup
    inputs:
      value: "raw:lower"
    outputs:
      value: "category:upper"
    options:
      TV:
        - tv
"""

_REPEATED_EXTENSIONS = """
name: repeated-extensions
parse:
  - template: "{raw} - {title}"
render:
  - template: "{first}_{second}_{title}"
extensions:
  - name: builtin:lookup
    inputs:
      value: raw
    outputs:
      value: first
    options:
      TV:
        - tv
  - name: builtin:lookup
    inputs:
      value: raw
    outputs:
      value: second
    options:
      Television:
        - tv
"""


class _GroupSize(Extender):
    """输出当前组成员数的测试插件。"""

    name = "group_size"
    input_ports = ()
    output_ports = ("size",)
    system_bindings = MappingProxyType({"members": SystemField.GROUP_MEMBERS})

    def extend(
        self,
        input_values: Mapping[str, TokenValue],
        system_values: Mapping[str, SystemValue],
        *,
        options: Mapping[str, object],
    ) -> Mapping[str, TokenValue]:
        """按系统字段返回组大小。"""
        value = str(len(system_values["members"]))
        return {"size": TokenValue(value=value, raw=value, operations=())}


class ParityTest(unittest.TestCase):
    """验证同一个输入在两个引擎上得到同一终态。"""

    def _catalogs(self):
        """返回旧插件目录和它的新内核适配器。"""
        catalog = PluginCatalog.discover(
            (
                Domain(name="builtin", extenders=(Map, Lookup)),
                Domain(name="test", extenders=(_GroupSize,)),
            ),
            resources=ExtenderResources(),
        )
        return catalog, ExtenderCatalog(catalog)

    def _normalize(self, evaluation):
        """把一个引擎观测归一化为可比较的元组。"""
        match evaluation:
            case Produced(stem=stem, gaps=gaps):
                return ("planned", stem, self._gaps(gaps), "")
            case Blocked(gaps=gaps):
                return ("blocked", None, self._gaps(gaps), "EngineError")
            case Unmatched():
                return ("unmatched", None, (), "UnmatchedError")
            case Failed():
                return ("failed", None, (), "EngineError")
            case Skipped():
                return ("skipped", None, (), "")
            case _:
                raise AssertionError(f"未知观测：{evaluation!r}")

    @staticmethod
    def _gaps(gaps):
        """把缺口压缩为可比较的字段与代码。"""
        return tuple((gap.field, gap.code) for gap in gaps)

    def _run_engine(self, engine, rule: str, path: Path):
        """运行一个引擎并归一化结果。"""
        return self._normalize(engine.evaluate(rule, (path,))[path])

    def _run_batch(self, engine, rule: str, paths: tuple[Path, ...]):
        """运行一个批次并按路径归一化结果。"""
        outcomes = engine.evaluate(rule, paths)
        return {path: self._normalize(outcomes[path]) for path in paths}

    def test_corpus_matches_between_engines(self) -> None:
        """现有语料在新旧引擎上的终态一致。"""
        catalog, kernel_catalog = self._catalogs()
        legacy = LegacyEngine(
            YamlCodec(),
            extenders=catalog,
            delimiters=TEST_DELIMITERS,
        )
        kernel = KernelEngine(
            KernelCodec(),
            assemble_engine(catalog=kernel_catalog),
        )
        cases = yaml.safe_load(_CORPUS.read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case["name"]), TemporaryDirectory() as root:
                path = Path(root) / f"{case['stem']}{case.get('suffix', '.txt')}"
                path.write_text("x", encoding="utf-8")
                self.assertEqual(
                    self._run_engine(legacy, case["rule"], path),
                    self._run_engine(kernel, case["rule"], path),
                )

    def test_builtin_lookup_matches_between_engines(self) -> None:
        """旧 extensions 与新 plugins 的内置 lookup 输出一致。"""
        catalog, kernel_catalog = self._catalogs()
        legacy = LegacyEngine(
            YamlCodec(),
            extenders=catalog,
            delimiters=TEST_DELIMITERS,
        )
        kernel = KernelEngine(
            KernelCodec(),
            assemble_engine(catalog=kernel_catalog),
        )
        with TemporaryDirectory() as root:
            path = Path(root) / "tv - Show.txt"
            path.write_text("x", encoding="utf-8")
            legacy_outcome = self._run_engine(legacy, _LEGACY_LOOKUP, path)
            kernel_outcome = self._run_engine(kernel, _KERNEL_LOOKUP, path)
            self.assertEqual(legacy_outcome, kernel_outcome)
            self.assertEqual(legacy_outcome[1], "TV_Show")

    def test_builtin_lookup_miss_matches_between_engines(self) -> None:
        """内置 lookup 未命中时两个引擎都按文件失败处理。"""
        catalog, kernel_catalog = self._catalogs()
        legacy = LegacyEngine(
            YamlCodec(),
            extenders=catalog,
            delimiters=TEST_DELIMITERS,
        )
        kernel = KernelEngine(
            KernelCodec(),
            assemble_engine(catalog=kernel_catalog),
        )
        with TemporaryDirectory() as root:
            path = Path(root) / "movie - Show.txt"
            path.write_text("x", encoding="utf-8")
            legacy_outcome = self._run_engine(legacy, _LEGACY_LOOKUP, path)
            kernel_outcome = self._run_engine(kernel, _KERNEL_LOOKUP, path)
            self.assertEqual(legacy_outcome, kernel_outcome)
            self.assertEqual(legacy_outcome[0], "failed")
            self.assertEqual(legacy_outcome[2], ())

    def test_specificity_matches_between_engines(self) -> None:
        """带 digits 约束的分支在两边都比无约束分支更具体。"""
        catalog, kernel_catalog = self._catalogs()
        legacy = LegacyEngine(
            YamlCodec(),
            extenders=catalog,
            delimiters=TEST_DELIMITERS,
        )
        kernel = KernelEngine(
            KernelCodec(),
            assemble_engine(catalog=kernel_catalog),
        )
        with TemporaryDirectory() as root:
            path = Path(root) / "A - 1.txt"
            path.write_text("x", encoding="utf-8")
            legacy_outcome = self._run_engine(legacy, _SPECIFICITY_RULE, path)
            kernel_outcome = self._run_engine(kernel, _SPECIFICITY_RULE, path)
            self.assertEqual(legacy_outcome, kernel_outcome)
            self.assertEqual(legacy_outcome[0], "planned")
            self.assertEqual(legacy_outcome[1], "1")

    def test_legacy_extensions_are_compatible(self) -> None:
        """旧 extensions 的端口加工由新内核兼容读取。"""
        catalog, kernel_catalog = self._catalogs()
        legacy = LegacyEngine(
            YamlCodec(),
            extenders=catalog,
            delimiters=TEST_DELIMITERS,
        )
        kernel = KernelEngine(
            KernelCodec(),
            assemble_engine(catalog=kernel_catalog),
        )
        with TemporaryDirectory() as root:
            path = Path(root) / "TV - Show.txt"
            path.write_text("x", encoding="utf-8")
            legacy_outcome = self._run_engine(legacy, _LEGACY_EXTENSIONS, path)
            kernel_outcome = self._run_engine(kernel, _LEGACY_EXTENSIONS, path)
            self.assertEqual(legacy_outcome, kernel_outcome)
            self.assertEqual(legacy_outcome[1], "TV_Show")

    def test_repeated_legacy_extensions_are_compatible(self) -> None:
        """重复插件名通过实例别名区分，来源仍保留旧插件名。"""
        catalog, kernel_catalog = self._catalogs()
        legacy = LegacyEngine(
            YamlCodec(),
            extenders=catalog,
            delimiters=TEST_DELIMITERS,
        )
        kernel = KernelEngine(
            KernelCodec(),
            assemble_engine(catalog=kernel_catalog),
        )
        with TemporaryDirectory() as root:
            path = Path(root) / "tv - Show.txt"
            path.write_text("x", encoding="utf-8")
            legacy_outcome = self._run_engine(legacy, _REPEATED_EXTENSIONS, path)
            kernel_outcome = self._run_engine(kernel, _REPEATED_EXTENSIONS, path)
            self.assertEqual(legacy_outcome, kernel_outcome)
            self.assertEqual(legacy_outcome[1], "TV_Television_Show")

    def test_classifier_specificity_matches_between_engines(self) -> None:
        """en/cn 捕获类别在两边都按类别约束选择分支。"""
        catalog, kernel_catalog = self._catalogs()
        legacy = LegacyEngine(
            YamlCodec(),
            extenders=catalog,
            delimiters=TEST_DELIMITERS,
        )
        kernel = KernelEngine(
            KernelCodec(),
            assemble_engine(catalog=kernel_catalog),
        )
        with TemporaryDirectory() as root:
            english = Path(root) / "Alpha - 1.txt"
            chinese = Path(root) / "标题 - 1.txt"
            for path in (english, chinese):
                path.write_text("x", encoding="utf-8")
            for path, expected in ((english, "Alpha"), (chinese, "标题")):
                with self.subTest(path=path.name):
                    legacy_outcome = self._run_engine(legacy, _CLASSIFIER_RULE, path)
                    kernel_outcome = self._run_engine(kernel, _CLASSIFIER_RULE, path)
                    self.assertEqual(legacy_outcome, kernel_outcome)
                    self.assertEqual(kernel_outcome[1], expected)

    def test_edit_distance_group_matches_between_engines(self) -> None:
        """编辑距离分组在两个引擎上得到同一组成员。"""
        catalog, kernel_catalog = self._catalogs()
        legacy = LegacyEngine(
            YamlCodec(),
            extenders=catalog,
            delimiters=TEST_DELIMITERS,
        )
        kernel = KernelEngine(
            KernelCodec(),
            assemble_engine(catalog=kernel_catalog),
        )
        with TemporaryDirectory() as root:
            first = Path(root) / "Show One.txt"
            second = Path(root) / "Show One!.txt"
            for path in (first, second):
                path.write_text("x", encoding="utf-8")
            paths = (first, second)
            legacy_outcomes = self._run_batch(legacy, _LEGACY_DISTANCE_GROUP, paths)
            kernel_outcomes = self._run_batch(kernel, _KERNEL_DISTANCE_GROUP, paths)
            self.assertEqual(legacy_outcomes, kernel_outcomes)
            self.assertEqual(kernel_outcomes[first][1], "2_Show One")

    def test_date_format_matches_between_engines(self) -> None:
        """日期格式清洗器在两个引擎上得到同一结果。"""
        catalog, kernel_catalog = self._catalogs()
        legacy = LegacyEngine(
            YamlCodec(),
            extenders=catalog,
            delimiters=TEST_DELIMITERS,
        )
        kernel = KernelEngine(
            KernelCodec(),
            assemble_engine(catalog=kernel_catalog),
        )
        with TemporaryDirectory() as root:
            path = Path(root) / "2024-01-02.txt"
            path.write_text("x", encoding="utf-8")
            legacy_outcome = self._run_engine(legacy, _DATE_RULE, path)
            kernel_outcome = self._run_engine(kernel, _DATE_RULE, path)
            self.assertEqual(legacy_outcome, kernel_outcome)
            self.assertEqual(legacy_outcome[1], "2024")

    def test_group_and_system_bindings_match_between_engines(self) -> None:
        """分组结果通过系统字段传给插件，两边输出一致。"""
        catalog, kernel_catalog = self._catalogs()
        legacy = LegacyEngine(
            YamlCodec(),
            extenders=catalog,
            delimiters=TEST_DELIMITERS,
        )
        kernel = KernelEngine(
            KernelCodec(),
            assemble_engine(catalog=kernel_catalog),
        )
        with TemporaryDirectory() as root:
            first = Path(root) / "Alpha One.txt"
            second = Path(root) / "AlphaOne.txt"
            for path in (first, second):
                path.write_text("x", encoding="utf-8")
            paths = (first, second)
            legacy_outcomes = self._run_batch(legacy, _LEGACY_GROUP, paths)
            kernel_outcomes = self._run_batch(kernel, _KERNEL_GROUP, paths)
            self.assertEqual(legacy_outcomes, kernel_outcomes)
            self.assertEqual(kernel_outcomes[first][1], "2_Alpha One")
            self.assertEqual(kernel_outcomes[second][1], "2_AlphaOne")


if __name__ == "__main__":
    unittest.main()
