"""python -m sr 入口。"""

import subprocess
import sys
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]


class ModuleEntryTest(unittest.TestCase):
    """验证模块入口转发到 CLI。"""

    def test_version_exits_zero(self) -> None:
        """python -m sr.cli --version 正常输出。"""
        result = subprocess.run(
            [sys.executable, "-m", "sr.cli", "--version"],
            cwd=_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("sr ", result.stdout)


if __name__ == "__main__":
    unittest.main()
