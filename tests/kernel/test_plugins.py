"""新内核通过旧 Extender 适配器运行内置插件。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.adapters.kernel import KernelCodec
from sr.bootstrap import assemble_kernel_application
from sr.configuration import Configuration

_RULE = """
name: kernel-plugin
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
group:
  - token: title
"""


class KernelPluginTest(unittest.TestCase):
    """验证内置 lookup 和 group 能通过新内核计划。"""

    def test_builtin_lookup_and_group_plan(self) -> None:
        """旧 Extender 适配器按插件端口绑定产出字段。"""
        with TemporaryDirectory() as root:
            base = Path(root)
            files = base / "files"
            files.mkdir()
            state = base / "state"
            source = files / "tv - Show.txt"
            source.write_text("x", encoding="utf-8")
            rule = base / "rule.yaml"
            rule.write_text(_RULE, encoding="utf-8")

            service = assemble_kernel_application(Configuration(state_dir=state))
            batch = service.plan(files, rule)
            change = batch.changes[0]
            self.assertFalse(change.blocked)
            self.assertFalse(change.failed)
            self.assertEqual(change.target.name, "TV_Show.txt")

    def test_codec_round_trip_keeps_plugins_and_group(self) -> None:
        """编码后再解码保留插件绑定和分组声明。"""
        codec = KernelCodec()
        rule = codec.decode(_RULE)
        restored = codec.decode(codec.encode(rule))
        self.assertEqual([item.name for item in restored.plugins], ["lookup"])
        self.assertEqual([item.token for item in restored.group], ["title"])


if __name__ == "__main__":
    unittest.main()
