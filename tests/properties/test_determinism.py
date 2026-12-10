"""单文件结果不受文件顺序和线程数影响。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sr.core.resolution.fact import Fact
from sr.core.runtime.run import run_compiled
from tests.support.harness import compile_rule, gap_pairs, outcome

_RULE = """
name: determinism
parse:
  - template: "{title} - {index=digits}"
render:
  - template: "{title}-{year}"
fields:
  year:
    allowed: [filename, human]
    required: [human]
"""

_NAMES = ("A - 1.txt", "B - 2.txt", "C.txt")


def _states(
    *, max_workers: int, reverse: bool
) -> dict[str, tuple[str, str | None, tuple]]:
    """在临时目录运行同一批文件并提取稳定结果。"""
    compiled = compile_rule(_RULE)
    with TemporaryDirectory() as root:
        paths = [Path(root) / name for name in _NAMES]
        paths.reverse() if reverse else None
        facts = (
            Fact(
                subject=str(Path(root) / "A - 1.txt"),
                field="year",
                value="2024",
                source="human",
            ),
        )
        result = run_compiled(
            tuple(paths),
            (compiled,),
            facts=facts,
            max_workers=max_workers,
        )
        return {
            path.name: (
                outcome(result[path]),
                result[path].result,
                gap_pairs(result[path]),
            )
            for path in paths
        }


class DeterminismTest(unittest.TestCase):
    """验证批次顺序和并发不会改变单文件结果。"""

    def test_parallel_matches_serial(self) -> None:
        """max_workers=4 与单线程的每文件结果一致。"""
        self.assertEqual(
            _states(max_workers=1, reverse=False), _states(max_workers=4, reverse=False)
        )

    def test_file_order_does_not_change_results(self) -> None:
        """打乱文件顺序不改变每文件结果。"""
        self.assertEqual(
            _states(max_workers=1, reverse=False),
            _states(max_workers=1, reverse=True),
        )

    def test_mixed_outcomes_are_all_terminal(self) -> None:
        """混合批次中的每个文件都有唯一终态。"""
        states = _states(max_workers=4, reverse=False)
        self.assertEqual(states["A - 1.txt"][0], "renamed")
        self.assertEqual(states["B - 2.txt"][0], "blocked")
        self.assertEqual(states["C.txt"][0], "unmatched")


if __name__ == "__main__":
    unittest.main()
