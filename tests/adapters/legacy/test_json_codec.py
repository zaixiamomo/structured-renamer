"""JSON 规则编解码的简写、往返和严格性。"""

import unittest

from pydantic import ValidationError

from sr.adapters.legacy import JsonCodec


class JsonCodecTest(unittest.TestCase):
    """验证 JSON 到 Rule 的转换和严格性。"""

    def test_decode_shorthand_strings(self) -> None:
        """模板、加工和条件支持字符串简写。"""
        rule = JsonCodec().decode(
            """
{
  "name": "t",
  "transform": {"parse": "lower", "render": "upper"},
  "parse": [
    {"template": "{title}", "condition": "title == 'a'"}
  ],
  "render": [{"template": "{title}"}]
}
"""
        )
        self.assertEqual(rule.transform["parse"].text, "lower")
        self.assertEqual(rule.transform["render"].text, "upper")
        self.assertEqual(rule.parse[0].condition.text, "title == 'a'")

    def test_template_object_rejected(self) -> None:
        """规则中不再允许声明模板定界符对象。"""
        with self.assertRaises(ValidationError):
            JsonCodec().decode(
                """
{
  "name": "t",
  "parse": [
    {"template": {"text": "<title>", "open": "<", "close": ">"}}
  ],
  "render": [{"template": "{title}"}]
}
"""
            )

    def test_encode_decode_round_trip(self) -> None:
        """编码后的规则可以再次解码并保留主要声明。"""
        codec = JsonCodec()
        rule = codec.decode(
            """
{
  "name": "t",
  "parse": [{"template": "{index=digits} - {title}"}],
  "render": [{"template": "{index:zpad(3)}_{title}"}],
  "group": [{"token": "index=int", "partition": "equal"}],
  "fields": {"title": {"allowed": ["filename", "media"], "required": ["media"]}}
}
"""
        )
        decoded = codec.decode(codec.encode(rule))
        self.assertEqual(decoded, rule)

    def test_duplicate_key_rejected(self) -> None:
        """JSON 对象不允许重复键。"""
        with self.assertRaisesRegex(ValueError, "重复键：name"):
            JsonCodec().decode(
                """
{
  "name": "t",
  "name": "u",
  "parse": [{"template": "{title}"}],
  "render": [{"template": "{title}"}]
}
"""
            )

    def test_non_finite_number_rejected(self) -> None:
        """JSON 标准之外的 NaN 和 Infinity 被拒绝。"""
        with self.assertRaisesRegex(ValueError, "JSON 不支持常量"):
            JsonCodec().decode(
                """
{
  "name": "t",
  "parse": [{"template": "{title}"}],
  "render": [{"template": "{title}"}],
  "extensions": [{
    "name": "builtin:map",
    "inputs": {"value": "title"},
    "outputs": {"value": "value"},
    "options": {"value": NaN}
  }]
}
"""
            )

    def test_non_object_rejected(self) -> None:
        """JSON 规则顶层必须是对象。"""
        with self.assertRaisesRegex(TypeError, "顶层必须是对象"):
            JsonCodec().decode('["name"]')

    def test_unknown_top_level_key_rejected(self) -> None:
        """未知顶层字段被拒绝。"""
        with self.assertRaises(ValidationError):
            JsonCodec().decode(
                """
{
  "name": "t",
  "unknown": true,
  "parse": [{"template": "{title}"}],
  "render": [{"template": "{title}"}]
}
"""
            )

    def test_non_string_input_rejected(self) -> None:
        """解码输入必须是字符串。"""
        with self.assertRaises(TypeError):
            JsonCodec().decode(1)

    def test_encode_rejects_non_rule(self) -> None:
        """编码对象必须是 Rule。"""
        with self.assertRaisesRegex(TypeError, "必须是 Rule"):
            JsonCodec().encode("not a rule")


if __name__ == "__main__":
    unittest.main()
