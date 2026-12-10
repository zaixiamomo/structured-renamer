"""管线上下文的错误边界和成员状态。"""

import unittest
from pathlib import Path
from types import MappingProxyType

from sr.core.runtime.context import PipelineContext
from sr.core.runtime.errors import FileError, PipelineError
from sr.core.runtime.evaluator import Evaluator
from sr.core.runtime.state import FileState


class ContextTest(unittest.TestCase):
    """验证上下文补全、错误边界和求值器前置条件。"""

    def _context(self, *names: str) -> tuple[tuple[Path, ...], PipelineContext]:
        """构造包含若干成员的上下文。"""
        paths = tuple(Path.cwd() / name for name in names or ("a.txt",))
        return paths, PipelineContext(
            files={path: FileState() for path in paths},
            rules=(),
        )

    def test_files_get_path_filled(self) -> None:
        """构造上下文时把路径写入文件状态。"""
        (path,), context = self._context()
        self.assertEqual(context.files[path].path, path)

    def test_extenders_are_frozen(self) -> None:
        """拓展映射被冻结为只读。"""
        _, context = self._context()
        self.assertIsInstance(context.extenders, MappingProxyType)

    def test_fail_rejects_unknown_member(self) -> None:
        """失败成员必须属于当前批次。"""
        _, context = self._context()
        with self.assertRaisesRegex(PipelineError, "不属于当前批次"):
            context.fail(Path.cwd() / "other.txt", FileError("x", ValueError()))

    def test_fail_rejects_non_file_error(self) -> None:
        """失败必须使用 FileError。"""
        (path,), context = self._context()
        with self.assertRaisesRegex(PipelineError, "必须使用 FileError"):
            context.fail(path, ValueError("x"))

    def test_fail_keeps_first_error(self) -> None:
        """后续错误不覆盖第一个根因。"""
        (path,), context = self._context()
        first = FileError("matching", ValueError("first"))
        second = FileError("grouping", ValueError("second"))
        context.fail(path, first)
        context.fail(path, second)
        self.assertIs(context.files[path].error, first)
        self.assertEqual(context.failed, {path})

    def test_file_scope_requires_known_members(self) -> None:
        """错误边界必须指定当前成员。"""
        _, context = self._context()
        with (
            self.assertRaisesRegex(PipelineError, "必须指定当前批次"),
            context.file_scope("matching"),
        ):
            pass

    def test_file_scope_reraises_pipeline_error(self) -> None:
        """管线契约错误不归因到单个文件。"""
        (path,), context = self._context()
        with self.assertRaises(PipelineError), context.file_scope("matching", path):
            raise PipelineError("contract")

    def test_file_scope_wraps_ordinary_error(self) -> None:
        """普通异常转为 FileError 并标记所有受影响成员。"""
        paths, context = self._context("a.txt", "b.txt")
        with context.file_scope("grouping", *paths):
            raise ValueError("boom")
        for path in paths:
            error = context.files[path].error
            self.assertIsInstance(error, FileError)
            assert isinstance(error, FileError)
            self.assertEqual(error.stage, "grouping")
            self.assertIn("boom", str(error))
        self.assertEqual(context.failed, set(paths))

    def test_file_scope_preserves_existing_file_error(self) -> None:
        """已有 FileError 保留原对象。"""
        (path,), context = self._context()
        first = FileError("matching", ValueError("first"))
        context.fail(path, first)
        with context.file_scope("grouping", path):
            raise ValueError("second")
        self.assertIs(context.files[path].error, first)

    def test_require_evaluator_rejects_missing(self) -> None:
        """绑定前不能取得求值器。"""
        _, context = self._context()
        with self.assertRaisesRegex(PipelineError, "尚未完成来源绑定"):
            context.require_evaluator()

    def test_require_evaluator_returns_instance(self) -> None:
        """绑定后返回同一个求值器。"""
        _, context = self._context()
        evaluator = Evaluator({}, extenders={}, producers={})
        context.evaluator = evaluator
        self.assertIs(context.require_evaluator(), evaluator)


if __name__ == "__main__":
    unittest.main()
