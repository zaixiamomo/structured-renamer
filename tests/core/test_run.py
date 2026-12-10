"""批处理入口的参数校验。"""

import unittest
from pathlib import Path

from sr.core.runtime.run import run_compiled


class RunTest(unittest.TestCase):
    """验证 run_compiled 的输入约束。"""

    def test_non_positive_workers_rejected(self) -> None:
        """线程数必须是正整数。"""
        for workers in (0, -1, "1"):
            with (
                self.subTest(workers=workers),
                self.assertRaisesRegex(ValueError, "正整数"),
            ):
                run_compiled((), (), max_workers=workers)

    def test_relative_path_rejected(self) -> None:
        """文件路径必须是绝对路径。"""
        with self.assertRaisesRegex(ValueError, "绝对路径"):
            run_compiled((Path("a.txt"),), ())

    def test_empty_batch_returns_empty_mapping(self) -> None:
        """空批次返回空映射。"""
        self.assertEqual(dict(run_compiled((), ())), {})


if __name__ == "__main__":
    unittest.main()
