"""分组声明、组内借值和失败隔离。来源：docs/rule-reference.md#分组。"""

import unittest

from tests.support.harness import run_paths


class GroupingTest(unittest.TestCase):
    """验证分组键选择、借值和失败传播。"""

    def test_integer_key_groups_and_borrows_title(self) -> None:
        """整数键把 1 与 01 归为一组，缺失标题可以借用。"""
        rule = """
name: group
parse:
  - template: "{title} [{index=digits}]"
  - template: "{index=digits}"
render:
  - template: "{title}"
group:
  - token: index=int
"""
        states = run_paths(rule, ("Show [1].txt", "1.txt"))
        self.assertEqual(states["Show [1].txt"].result, "Show")
        self.assertEqual(states["1.txt"].result, "Show")
        members = sorted(path.name for path in states["1.txt"].group)
        self.assertEqual(members, ["1.txt", "Show [1].txt"])

    def test_first_non_empty_group_declaration_wins(self) -> None:
        """每条规则只使用第一个命中的分组声明。"""
        rule = """
name: group
parse:
  - template: "{title} [{index=digits}]"
render:
  - template: "{title}"
group:
  - token: index=int
  - token: title:trim|lower
"""
        states = run_paths(
            rule,
            ("Show [1].txt", "Other [1].txt", "Show [2].txt"),
        )
        first = sorted(path.name for path in states["Show [1].txt"].group)
        self.assertEqual(first, ["Other [1].txt", "Show [1].txt"])
        second = sorted(path.name for path in states["Show [2].txt"].group)
        self.assertEqual(second, ["Show [2].txt"])

    def test_group_conversion_failure_affects_bucket(self) -> None:
        """同组一个键转换失败时，桶内所有文件都失败。"""
        rule = """
name: group
parse:
  - template: "{index}"
render:
  - template: "{index}"
group:
  - token: index=int
"""
        states = run_paths(rule, ("1.txt", "x.txt"))
        for name, state in states.items():
            with self.subTest(name=name):
                self.assertIsNotNone(state.error)
                self.assertIsNone(state.result)

    def test_without_group_each_file_is_its_own_group(self) -> None:
        """未配置分组时每个文件独立成组。"""
        rule = """
name: group
parse:
  - template: "{index=digits}"
render:
  - template: "{index}"
"""
        states = run_paths(rule, ("1.txt", "2.txt"))
        for name, state in states.items():
            self.assertEqual(tuple(path.name for path in state.group), (name,))


if __name__ == "__main__":
    unittest.main()
