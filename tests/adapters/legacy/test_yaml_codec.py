"""YAML 规则的简写、往返和受限特性。来源：docs/rule-reference.md。"""

import unittest

import yaml
from pydantic import ValidationError

from sr.adapters.legacy import YamlCodec


class YamlCodecTest(unittest.TestCase):
    """验证 YAML 到 Rule 的转换和安全限制。"""

    def test_decode_shorthand_strings(self) -> None:
        """模板、加工和条件支持字符串简写。"""
        rule = YamlCodec().decode(
            """
name: t
transform:
  parse: lower
  render: upper
parse:
  - template: "{title}"
    condition: 'title == "a"'
render:
  - template: "{title}"
"""
        )
        self.assertEqual(rule.transform["parse"].text, "lower")
        self.assertEqual(rule.transform["render"].text, "upper")
        self.assertEqual(rule.parse[0].condition.text, 'title == "a"')

    def test_template_object_rejected(self) -> None:
        """规则中不再允许声明模板定界符对象。"""
        with self.assertRaises(ValidationError):
            YamlCodec().decode(
                """
name: t
parse:
  - template:
      text: "<title>"
      open: "<"
      close: ">"
render:
  - template: "{title}"
"""
            )

    def test_encode_decode_round_trip(self) -> None:
        """编码后的规则可以再次解码并保留主要声明。"""
        codec = YamlCodec()
        rule = codec.decode(
            """
name: t
parse:
  - template: "{index=digits} - {title}"
render:
  - template: "{index:zpad(3)}_{title}"
group:
  - token: index=int
    partition: equal
fields:
  title:
    allowed: [filename, media]
    required: [media]
"""
        )
        encoded = codec.encode(rule)
        decoded = codec.decode(encoded)
        self.assertEqual(decoded.name, "t")
        self.assertEqual(decoded.parse[0].text, "{index=digits} - {title}")
        self.assertEqual(decoded.render[0].text, "{index:zpad(3)}_{title}")
        self.assertEqual(decoded.group[0].token.name, "index")
        self.assertEqual(decoded.fields["title"].allowed, ("filename", "media"))
        self.assertEqual(decoded.fields["title"].required, ("media",))

    def test_anchor_and_alias_rejected(self) -> None:
        """禁止锚点和别名。"""
        text = """
name: t
parse: &shared
  - template: "{title}"
render: *shared
"""
        with self.assertRaises(yaml.YAMLError):
            YamlCodec().decode(text)

    def test_explicit_tag_rejected(self) -> None:
        """禁止显式标签。"""
        with self.assertRaises(yaml.YAMLError):
            YamlCodec().decode(
                """
name: !!str t
parse:
  - template: "{title}"
render:
  - template: "{title}"
"""
            )

    def test_duplicate_key_rejected(self) -> None:
        """禁止重复映射键。"""
        with self.assertRaises(yaml.YAMLError):
            YamlCodec().decode(
                """
name: t
name: u
parse:
  - template: "{title}"
render:
  - template: "{title}"
"""
            )

    def test_non_string_key_rejected(self) -> None:
        """映射键必须是字符串。"""
        with self.assertRaises(yaml.YAMLError):
            YamlCodec().decode(
                """
name: t
1: value
parse:
  - template: "{title}"
render:
  - template: "{title}"
"""
            )

    def test_unknown_top_level_key_rejected(self) -> None:
        """未知顶层字段被拒绝。"""
        with self.assertRaises(ValidationError):
            YamlCodec().decode(
                """
name: t
unknown: true
parse:
  - template: "{title}"
render:
  - template: "{title}"
"""
            )

    def test_unknown_branch_key_rejected(self) -> None:
        """未知分支字段被拒绝。"""
        with self.assertRaises(ValidationError):
            YamlCodec().decode(
                """
name: t
parse:
  - template: "{title}"
    unknown: true
render:
  - template: "{title}"
"""
            )

    def test_non_string_input_rejected(self) -> None:
        """解码输入必须是字符串。"""
        with self.assertRaises(TypeError):
            YamlCodec().decode(1)


class YamlCodecEncodeTest(unittest.TestCase):
    """验证完整规则的编码和再次解码。"""

    _FULL_RULE = """
name: full
transform:
  parse: lower
  render: 'replace(" ", "_")'
parse:
  - template: "[{index=digits}] - {title}"
render:
  - template: "{index:zpad(3)}_{title}"
group:
  - token: index=int
    partition: edit_distance(1)
fields:
  title:
    allowed: [filename, media]
    required: [media]
extensions:
  - name: builtin:lookup
    inputs:
      value: "title:trim|lower"
    outputs:
      value: "label:upper"
    options:
      reviewed: [a, b]
"""

    def test_full_rule_round_trip(self) -> None:
        """编码后再次解码保留全部主要声明。"""
        codec = YamlCodec()
        encoded = codec.encode(codec.decode(self._FULL_RULE))
        self.assertIn("transform", encoded)
        self.assertIn("group", encoded)
        self.assertIn("fields", encoded)
        self.assertIn("extensions", encoded)
        decoded = codec.decode(encoded)
        self.assertEqual(decoded.name, "full")
        self.assertEqual(decoded.transform["parse"].text, "lower")
        self.assertEqual(decoded.transform["render"].text, 'replace(" ", "_")')
        self.assertEqual(decoded.parse[0].text, "[{index=digits}] - {title}")
        self.assertEqual(decoded.group[0].token.name, "index")
        self.assertEqual(decoded.group[0].partition.text, "edit_distance(1)")
        self.assertEqual(decoded.fields["title"].allowed, ("filename", "media"))
        self.assertEqual(decoded.fields["title"].required, ("media",))
        self.assertEqual(decoded.extensions[0].name, "builtin:lookup")
        self.assertEqual(decoded.extensions[0].options["reviewed"], ["a", "b"])
        self.assertEqual(decoded.extensions[0].inputs["value"].name, "title")
        self.assertEqual(decoded.extensions[0].outputs["value"].name, "label")

    def test_encode_rejects_non_rule(self) -> None:
        """编码对象必须是 Rule。"""
        with self.assertRaisesRegex(TypeError, "必须是 Rule"):
            YamlCodec().encode("not a rule")

    def test_null_transform_is_ignored(self) -> None:
        """parse/render 为 null 时视为没有默认加工。"""
        rule = YamlCodec().decode(
            """
name: t
transform:
  parse: null
  render: null
parse:
  - template: "{title}"
render:
  - template: "{title}"
"""
        )
        self.assertFalse(rule.transform)

    def test_default_partition_is_omitted(self) -> None:
        """equal 作为默认划分方式不写入编码结果。"""
        codec = YamlCodec()
        rule = codec.decode(
            """
name: t
parse:
  - template: "{index=digits}"
render:
  - template: "{index}"
group:
  - token: index=int
"""
        )
        encoded = codec.encode(rule)
        self.assertNotIn("partition", encoded)
        self.assertEqual(codec.decode(encoded).group[0].token.name, "index")


if __name__ == "__main__":
    unittest.main()
