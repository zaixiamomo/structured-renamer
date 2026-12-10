"""FileState 的阶段一致性和容器冻结。"""

import unittest
from pathlib import Path
from types import MappingProxyType

from sr.core.contracts.values import TokenValue
from sr.core.resolution.gap import make_gap
from sr.core.runtime.state import FileState
from tests.support.harness import compile_rule

_RULE = compile_rule(
    """
name: state
parse:
  - template: "{title}"
render:
  - template: "{title}-{year}"
"""
)


def _value(text: str) -> TokenValue:
    """构造一个测试词段值。"""
    return TokenValue(value=text, raw=text, operations=())


class FileStateTest(unittest.TestCase):
    """验证文件状态在阶段之间的约束。"""

    def test_relative_path_rejected(self) -> None:
        """路径必须是绝对路径。"""
        with self.assertRaisesRegex(ValueError, "绝对路径"):
            FileState(path=Path("a.txt"))

    def test_match_fields_must_be_complete(self) -> None:
        """规则、分支和捕获必须同时出现。"""
        with self.assertRaisesRegex(ValueError, "匹配信息必须完整"):
            FileState(captures={"title": _value("A")})

    def test_render_requires_match_and_group(self) -> None:
        """选择正文前必须有规则和分组。"""
        with self.assertRaisesRegex(ValueError, "必须完成匹配和分组"):
            FileState(render=_RULE.render[0])

    def test_resolved_must_belong_to_render(self) -> None:
        """判定结果只能包含正文引用的字段。"""
        path = Path.cwd() / "a.txt"
        state = FileState(
            path=path,
            rule=_RULE,
            parse=_RULE.parse[0],
            captures={"title": _value("A")},
            group=(path,),
            render=_RULE.render[0],
        )
        with self.assertRaisesRegex(ValueError, "正文之外的字段"):
            FileState(
                path=path,
                rule=_RULE,
                parse=_RULE.parse[0],
                captures={"title": _value("A")},
                group=(path,),
                render=_RULE.render[0],
                resolved={"other": _value("X")},
            )
        self.assertIsNotNone(state.render)

    def test_values_must_match_render_fields(self) -> None:
        """字段准备必须完整覆盖正文引用。"""
        path = Path.cwd() / "a.txt"
        with self.assertRaisesRegex(ValueError, "字段必须完整对应所选正文"):
            FileState(
                path=path,
                rule=_RULE,
                parse=_RULE.parse[0],
                captures={"title": _value("A")},
                group=(path,),
                render=_RULE.render[0],
                values={"title": _value("A")},
            )

    def test_values_without_render_rejected(self) -> None:
        """没有选定正文时不能准备字段。"""
        path = Path.cwd() / "a.txt"
        with self.assertRaisesRegex(ValueError, "准备字段前必须选定正文"):
            FileState(
                path=path,
                rule=_RULE,
                parse=_RULE.parse[0],
                captures={"title": _value("A")},
                group=(path,),
                values={"title": _value("A")},
            )

    def test_result_requires_values(self) -> None:
        """生成结果前必须准备字段。"""
        path = Path.cwd() / "a.txt"
        with self.assertRaisesRegex(ValueError, "生成结果前必须完成字段准备"):
            FileState(
                path=path,
                rule=_RULE,
                parse=_RULE.parse[0],
                captures={"title": _value("A")},
                group=(path,),
                render=_RULE.render[0],
                result="A-2024",
            )

    def test_result_and_gaps_are_mutually_exclusive(self) -> None:
        """有缺口时不能生成结果。"""
        path = Path.cwd() / "a.txt"
        gap = make_gap(subject=str(path), field="year", code="missing")
        with self.assertRaisesRegex(ValueError, "不能生成结果"):
            FileState(
                path=path,
                rule=_RULE,
                parse=_RULE.parse[0],
                captures={"title": _value("A")},
                group=(path,),
                render=_RULE.render[0],
                values={
                    "title": _value("A"),
                    "year": _value("2024"),
                },
                result="A-2024",
                gaps=(gap,),
            )

    def test_valid_state_freezes_containers(self) -> None:
        """合法状态把映射和序列规范为只读容器。"""
        path = Path.cwd() / "a.txt"
        state = FileState(
            path=path,
            rule=_RULE,
            parse=_RULE.parse[0],
            captures={"title": _value("A")},
            group=[path],
            render=_RULE.render[0],
            values={
                "title": _value("A"),
                "year": _value("2024"),
            },
            result="A-2024",
        )
        self.assertIsInstance(state.captures, MappingProxyType)
        self.assertIsInstance(state.values, MappingProxyType)
        self.assertEqual(state.group, (path,))
        self.assertEqual(state.gaps, ())
        self.assertEqual(state.result, "A-2024")


if __name__ == "__main__":
    unittest.main()
