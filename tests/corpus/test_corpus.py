"""真实语料用例。来源：tests/corpus/cases.yaml。"""

import unittest
from dataclasses import dataclass
from pathlib import Path

import yaml

from tests.support.run import ENGINES, RunOutcome, run_rule

_CASES = Path(__file__).with_name("cases.yaml")
_OUTCOMES = {"renamed", "blocked", "failed", "unmatched"}


@dataclass(frozen=True)
class CorpusCase:
    """一条人工确认终态的真实语料。"""

    name: str
    rule: str
    stem: str
    suffix: str
    outcome: str
    source: str
    result: str | None = None
    gaps: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        """校验语料类别和必填字段。"""
        if self.outcome not in _OUTCOMES:
            raise ValueError(f"未知语料终态：{self.outcome!r}")
        if not self.name or not self.source:
            raise ValueError("语料必须有名称和来源")
        if self.outcome == "renamed" and not self.result:
            raise ValueError(f"改名词条 {self.name} 必须有 result")
        if self.outcome == "blocked" and not self.gaps:
            raise ValueError(f"阻断词条 {self.name} 必须有 gaps")


def _load_cases() -> tuple[CorpusCase, ...]:
    """读取并校验语料表。"""
    document = yaml.safe_load(_CASES.read_text(encoding="utf-8"))
    if not isinstance(document, list):
        raise TypeError("cases.yaml 顶层必须是列表")
    cases: list[CorpusCase] = []
    for item in document:
        gaps = tuple(tuple(gap) for gap in item.get("gaps", ()))
        cases.append(
            CorpusCase(
                name=item["name"],
                rule=item["rule"],
                stem=item["stem"],
                suffix=item.get("suffix", ".txt"),
                outcome=item["outcome"],
                source=item["source"],
                result=item.get("result"),
                gaps=gaps,
            )
        )
    return tuple(cases)


class CorpusTest(unittest.TestCase):
    """验证真实语料仍落在人工确认的终态。"""

    def test_cases_match_confirmed_outcome(self) -> None:
        """逐条语料在旧内核与新内核上都落在人工确认的终态。"""
        for case in _load_cases():
            for engine in ENGINES:
                with self.subTest(case=case.name, engine=engine):
                    result = run_rule(
                        case.rule,
                        case.stem,
                        suffix=case.suffix,
                        engine=engine,
                    )
                    self._assert_case(case, result)

    def _assert_case(self, case: "CorpusCase", result: RunOutcome) -> None:
        """比较单条语料的终态、名称与缺口。"""
        self.assertEqual(result.status, case.outcome)
        if case.outcome == "renamed":
            self.assertEqual(result.stem, case.result)
        elif case.outcome == "blocked":
            self.assertEqual(result.gaps, case.gaps)


if __name__ == "__main__":
    unittest.main()
