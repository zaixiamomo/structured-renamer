"""YAML 与 JSON 对照模板及其完整规则校验。"""

import unittest
from pathlib import Path

from sr.adapters.legacy import JsonCodec, YamlCodec
from sr.core.strategies.extenders import Lookup
from tests.support.compilers import rule_compiler

_TEMPLATES = Path(__file__).resolve().parents[2] / "templates"


class RuleTemplateFormatTest(unittest.TestCase):
    """验证两份模板描述同一条完整规则。"""

    def test_yaml_and_json_templates_are_equivalent(self) -> None:
        """同一规则在两种格式中解码后完全一致。"""
        yaml_text = (_TEMPLATES / "rule.yaml").read_text(encoding="utf-8")
        json_text = (_TEMPLATES / "rule.json").read_text(encoding="utf-8")
        yaml_rule = YamlCodec().decode(yaml_text)
        json_rule = JsonCodec().decode(json_text)
        self.assertEqual(json_rule, yaml_rule)

    def test_templates_cover_every_rule_section(self) -> None:
        """模板覆盖全部规则段落和主要简写形式。"""
        text = (_TEMPLATES / "rule.json").read_text(encoding="utf-8")
        rule = JsonCodec().decode(text)
        self.assertEqual(rule.name, "complete-format-demo")
        self.assertEqual(set(rule.transform or {}), {"parse", "render"})
        self.assertEqual(rule.parse[0].text, "{category} - {index=digits} - {title}")
        self.assertEqual(rule.parse[1].text, "[{group}] {index=digits} - {title}")
        self.assertEqual(rule.parse[1].transform.text, "lower")
        self.assertEqual(rule.transform["render"].text, "replace(' ', '_')")
        self.assertEqual(rule.render[0].condition.text, "file.suffix == '.mkv'")
        self.assertEqual(rule.group[1].token.name, "title")
        self.assertEqual(rule.group[1].partition.text, "edit_distance(1)")
        self.assertEqual(rule.fields["title"].allowed, ("filename", "media", "human"))
        self.assertEqual(rule.extensions[0].name, "builtin:lookup")
        self.assertEqual(rule.extensions[0].inputs["value"].name, "category")
        self.assertEqual(rule.extensions[0].options["TV"], ["tv", "television"])

    def test_complete_template_compiles(self) -> None:
        """完整模板能通过编译期的词段、条件和拓展端口校验。"""
        text = (_TEMPLATES / "rule.yaml").read_text(encoding="utf-8")
        rule = YamlCodec().decode(text)
        compiled = rule_compiler({"builtin:lookup": Lookup}).compile(rule)
        self.assertEqual(compiled.name, "complete-format-demo")
        self.assertEqual(len(compiled.parse), 2)
        self.assertEqual(len(compiled.render), 2)
        self.assertEqual(len(compiled.group or ()), 2)


if __name__ == "__main__":
    unittest.main()
