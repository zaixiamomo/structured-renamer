"""规则文本格式的自动分派。"""

import unittest

from sr.adapters.legacy import FormatCodec


class FormatCodecTest(unittest.TestCase):
    """验证自动分派同时接受 YAML 和 JSON。"""

    def test_decode_detects_both_formats(self) -> None:
        """块样式 YAML 和 JSON 对象都能解码为同一条规则。"""
        codec = FormatCodec()
        yaml_rule = codec.decode(
            """
name: t
parse:
  - template: "{title}"
render:
  - template: "{title}"
"""
        )
        json_rule = codec.decode(
            """
{
  "name": "t",
  "parse": [{"template": "{title}"}],
  "render": [{"template": "{title}"}]
}
"""
        )
        self.assertEqual(json_rule, yaml_rule)

    def test_encode_round_trip(self) -> None:
        """编码使用 YAML，并可再次自动识别。"""
        codec = FormatCodec()
        rule = codec.decode(
            """
{
  "name": "t",
  "parse": [{"template": "{title}"}],
  "render": [{"template": "{title}"}]
}
"""
        )
        self.assertEqual(codec.decode(codec.encode(rule)), rule)

    def test_yaml_flow_mapping_falls_back_to_yaml(self) -> None:
        """以 { 开头的 YAML 流式映射仍按 YAML 解析。"""
        rule = FormatCodec().decode(
            '{name: t, parse: [{template: "{title}"}], render: [{template: "{title}"}]}'
        )
        self.assertEqual(rule.name, "t")
        self.assertEqual(rule.parse[0].text, "{title}")


if __name__ == "__main__":
    unittest.main()
