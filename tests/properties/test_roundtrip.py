"""文法生成的合法名称必须能被解析并渲染回独立参考结果。"""

import random
import unittest

from tests.support.compilers import template_compiler
from tests.support.generate import (
    Field,
    Literal,
    generate_fields,
    render_text,
    template_text,
)
from tests.support.harness import run_rule

_PARTS = (
    Field("category", "en", transform="lower"),
    Literal(" - "),
    Field("index", "digits"),
    Literal(" - "),
    Field("title"),
)


class ParseRenderRoundTripTest(unittest.TestCase):
    """验证解析和输出共享同一组字段。"""

    def test_generated_names_parse_back(self) -> None:
        """文法生成的名称还原为生成时的字段。"""
        template = template_text(_PARTS)
        rule = f"""name: roundtrip
parse:
  - template: '{template}'
render:
  - template: '{{index:zpad(3)}}_{{category}}_{{title:replace(" ", "_")}}'
"""
        for seed in range(100):
            rng = random.Random(seed)
            fields = generate_fields(_PARTS, rng)
            text = render_text(_PARTS, fields)
            with self.subTest(seed=seed, text=text):
                state = run_rule(rule, text, suffix=".mkv")
                self.assertIsNone(state.error)
                self.assertIsNotNone(state.captures)
                assert state.captures is not None
                self.assertEqual(state.captures["category"].raw, fields["category"])
                self.assertEqual(
                    state.captures["category"].value, fields["category"].lower()
                )
                self.assertEqual(state.captures["index"].value, fields["index"])
                self.assertEqual(state.captures["title"].value, fields["title"])
                expected = (
                    f"{fields['index'].zfill(3)}_"
                    f"{fields['category'].lower()}_"
                    f"{fields['title'].replace(' ', '_')}"
                )
                self.assertEqual(state.result, expected)

    def test_generated_digits_only_match_digit_class(self) -> None:
        """数字类别的生成值全部命中，非数字全部不命中。"""
        from sr.core.compilation.template import Template

        compiled = template_compiler().compile(
            Template(text="{index=digits}"),
            "parse",
        )
        for seed in range(50):
            rng = random.Random(seed)
            fields = generate_fields((Field("index", "digits"),), rng)
            value = fields["index"]
            with self.subTest(seed=seed, value=value):
                self.assertIsNotNone(compiled.match(value))
        for text in ("", "A", "1a", " ", "-1", "١٢٣"):
            with self.subTest(text=text):
                self.assertIsNone(compiled.match(text))


if __name__ == "__main__":
    unittest.main()
