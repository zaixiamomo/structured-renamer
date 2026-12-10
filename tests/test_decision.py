"""判定值作为唯一最终值的回归测试。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.adapters.legacy import YamlCodec
from sr.core.contracts.extender import Extender
from sr.core.contracts.values import TokenValue
from sr.core.resolution.fact import Fact
from sr.core.runtime.run import run_compiled
from tests.support.compilers import rule_compiler


class _Derive(Extender):
    """把输入文本加上前缀后作为输出。"""

    name = "test:derive"
    input_ports = ("text",)
    output_ports = ("subtitle",)

    def extend(self, input_values, system_values, *, options):
        """返回带前缀的输出字段。"""
        text = input_values["text"].value
        return {
            "subtitle": TokenValue(
                value=f"sub:{text}",
                raw=f"sub:{text}",
                operations=(),
            )
        }


class DecisionTest(unittest.TestCase):
    """验证判定结果对扩展输入与渲染都生效。"""

    def test_extension_input_uses_arbitrated_value(self) -> None:
        """扩展输入读取判定后的值，而不是文件名捕获。"""
        rule = """
name: t
parse:
  - template: "{title} - {index}"
render:
  - template: "{title} [{subtitle}]"
fields:
  title:
    allowed: [media]
extensions:
  - name: test:derive
    inputs:
      text: title
    outputs:
      subtitle: subtitle
"""
        with TemporaryDirectory() as root:
            path = Path(root) / "FILE - 01.txt"
            state = self._run(rule, path, title="MEDIA")
        self.assertIsNone(state.error)
        self.assertEqual(state.result, "MEDIA [sub:MEDIA]")

    def test_upstream_field_is_decided_first(self) -> None:
        """正文顺序不影响判定顺序，上游字段先定稿。"""
        rule = """
name: t
parse:
  - template: "{title} - {index}"
render:
  - template: "{subtitle}-{title}"
fields:
  title:
    allowed: [media]
  subtitle:
    allowed: [test:derive]
    required: [test:derive]
extensions:
  - name: test:derive
    inputs:
      text: title
    outputs:
      subtitle: subtitle
"""
        with TemporaryDirectory() as root:
            path = Path(root) / "FILE - 01.txt"
            state = self._run(rule, path, title="MEDIA")
        self.assertIsNone(state.error)
        self.assertEqual(state.result, "sub:MEDIA-MEDIA")

    def _run(self, rule: str, path: Path, *, title: str):
        """编译规则并在单个文件上运行。"""
        compiled = rule_compiler({"test:derive": _Derive}).compile(
            YamlCodec().decode(rule)
        )
        return run_compiled(
            (path,),
            (compiled,),
            extenders={"test:derive": _Derive()},
            facts=(
                Fact(
                    subject=str(path),
                    field="title",
                    value=title,
                    source="media",
                ),
            ),
        )[path]


if __name__ == "__main__":
    unittest.main()
