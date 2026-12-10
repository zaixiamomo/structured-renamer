"""系统字段的类型、绑定和读取。来源：docs/rule-reference.md#条件。"""

import unittest
from pathlib import Path

from sr.core.contracts.system import SystemField, check_system_bindings
from sr.core.runtime.errors import PipelineError
from sr.core.runtime.state import FileState
from sr.core.runtime.system import read_system_field, read_system_values


class SystemFieldTest(unittest.TestCase):
    """验证系统字段声明的类型约束。"""

    def test_value_types(self) -> None:
        """路径字段返回 Path，组成员返回 tuple，其余返回 str。"""
        self.assertIs(SystemField.FILE_PATH.value_type, Path)
        self.assertIs(SystemField.FILE_PARENT.value_type, Path)
        self.assertIs(SystemField.GROUP_MEMBERS.value_type, tuple)
        self.assertIs(SystemField.FILE_SUFFIX.value_type, str)

    def test_accepts_checks_value_type(self) -> None:
        """accepts 拒绝类型不符的值。"""
        self.assertTrue(SystemField.FILE_PATH.accepts(Path.cwd()))
        self.assertFalse(SystemField.FILE_PATH.accepts("path"))
        self.assertTrue(SystemField.GROUP_MEMBERS.accepts((Path.cwd(),)))
        self.assertFalse(SystemField.GROUP_MEMBERS.accepts(("path",)))
        self.assertFalse(SystemField.GROUP_MEMBERS.accepts([]))

    def test_unknown_field_rejected(self) -> None:
        """未知文件属性不能构造成系统字段。"""
        with self.assertRaises(ValueError):
            SystemField("file.unknown")

    def test_check_bindings_freezes_mapping(self) -> None:
        """绑定声明返回只读映射。"""
        bindings = check_system_bindings({"path": SystemField.FILE_PATH})
        self.assertEqual(bindings["path"], SystemField.FILE_PATH)
        with self.assertRaises(TypeError):
            bindings["other"] = SystemField.FILE_STEM

    def test_invalid_port_rejected(self) -> None:
        """端口名必须是合法标识符。"""
        with self.assertRaisesRegex(ValueError, "合法标识符"):
            check_system_bindings({"a-b": SystemField.FILE_PATH})

    def test_non_system_field_rejected(self) -> None:
        """绑定来源必须是 SystemField。"""
        with self.assertRaises(TypeError):
            check_system_bindings({"path": "file.path"})

    def test_non_mapping_rejected(self) -> None:
        """绑定必须是映射。"""
        with self.assertRaises(TypeError):
            check_system_bindings([])


class ReadSystemFieldTest(unittest.TestCase):
    """验证从文件状态读取系统字段。"""

    def test_reads_file_properties(self) -> None:
        """路径、文件名、主体、后缀和父目录按文档读取。"""
        path = Path.cwd() / "Show.S01E01.MKV"
        file = FileState(path=path)
        self.assertEqual(read_system_field(SystemField.FILE_PATH, file), path)
        self.assertEqual(read_system_field(SystemField.FILE_NAME, file), path.name)
        self.assertEqual(read_system_field(SystemField.FILE_STEM, file), path.stem)
        self.assertEqual(read_system_field(SystemField.FILE_SUFFIX, file), ".mkv")
        self.assertEqual(read_system_field(SystemField.FILE_PARENT, file), path.parent)
        self.assertEqual(
            read_system_field(SystemField.FILE_PARENT_NAME, file), path.parent.name
        )

    def test_group_members_require_non_empty(self) -> None:
        """空组成员视为未就绪。"""
        file = FileState(path=Path.cwd() / "a.txt")
        with self.assertRaisesRegex(PipelineError, "尚未就绪"):
            read_system_field(SystemField.GROUP_MEMBERS, file)

    def test_rule_name_requires_matched_rule(self) -> None:
        """未匹配规则时 rule.name 不可读。"""
        file = FileState(path=Path.cwd() / "a.txt")
        with self.assertRaises(PipelineError):
            read_system_field(SystemField.RULE_NAME, file)

    def test_missing_file_context_rejected(self) -> None:
        """没有文件上下文时读取失败。"""
        with self.assertRaisesRegex(PipelineError, "需要已固定路径"):
            read_system_field(SystemField.FILE_PATH, None)

    def test_read_system_values_by_port(self) -> None:
        """按端口声明批量读取系统字段。"""
        path = Path.cwd() / "Show.MKV"
        file = FileState(path=path, group=(path,))
        values = read_system_values(
            {
                "suffix": SystemField.FILE_SUFFIX,
                "members": SystemField.GROUP_MEMBERS,
            },
            file,
        )
        self.assertEqual(values["suffix"], ".mkv")
        self.assertEqual(values["members"], (path,))


if __name__ == "__main__":
    unittest.main()
