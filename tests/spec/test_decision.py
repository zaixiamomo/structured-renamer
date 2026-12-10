"""单字段来源判定：人工优先、允许来源与必要来源。"""

import unittest

from sr.core.resolution.decision import Decision, DecisionStatus, decide
from sr.core.resolution.fact import Fact, Observation, Outcome


def _fact(
    source: str, value: str, *, subject: str = "/a", field: str = "title"
) -> Fact:
    """构造一条测试事实。"""
    return Fact(subject=subject, field=field, value=value, source=source)


def _outcome(
    source: str,
    status: str,
    *,
    subject: str = "/a",
    field: str = "title",
) -> Outcome:
    """构造一条来源终态。"""
    return Outcome(subject=subject, field=field, status=status, source=source)


class DecideTest(unittest.TestCase):
    """验证判定结果的三种状态和原因。"""

    def _decide(
        self,
        observation: Observation,
        *,
        allowed: tuple[str, ...] = (),
        required: tuple[str, ...] = (),
    ) -> Decision:
        """调用单字段判定。"""
        return decide(
            subject="/a",
            field="title",
            observation=observation,
            allowed=allowed,
            required=required,
        )

    def test_human_value_wins(self) -> None:
        """人工事实优先，忽略其他来源。"""
        decision = self._decide(
            Observation(
                facts=(
                    _fact("filename", "A"),
                    _fact("human", "Human"),
                )
            )
        )
        self.assertEqual(decision.status, DecisionStatus.ACCEPTED)
        self.assertEqual(decision.value, "Human")
        self.assertEqual(decision.reason, "人工确认")

    def test_human_bypasses_allowed_sources(self) -> None:
        """人工事实不受 allowed 限制。"""
        decision = self._decide(
            Observation(facts=(_fact("human", "Human"),)),
            allowed=("filename",),
        )
        self.assertEqual(decision.status, DecisionStatus.ACCEPTED)
        self.assertEqual(decision.value, "Human")

    def test_human_conflict_is_reported(self) -> None:
        """多个人工值不一致时报冲突。"""
        decision = self._decide(
            Observation(
                facts=(
                    _fact("human", "A"),
                    _fact("human", "B"),
                )
            )
        )
        self.assertEqual(decision.status, DecisionStatus.CONFLICT)
        self.assertIsNone(decision.value)
        self.assertEqual(decision.code, "conflict")
        self.assertIn("人工确认冲突", decision.reason)

    def test_allowed_sources_filter_facts(self) -> None:
        """allowed 只保留声明的来源。"""
        observation = Observation(
            facts=(
                _fact("filename", "A"),
                _fact("media", "B"),
            )
        )
        decision = self._decide(observation, allowed=("filename",))
        self.assertEqual(decision.status, DecisionStatus.ACCEPTED)
        self.assertEqual(decision.value, "A")

    def test_empty_allowed_accepts_all_sources(self) -> None:
        """allowed 为空表示不限制来源。"""
        decision = self._decide(
            Observation(
                facts=(
                    _fact("filename", "A"),
                    _fact("media", "A"),
                )
            )
        )
        self.assertEqual(decision.status, DecisionStatus.ACCEPTED)
        self.assertEqual(decision.value, "A")

    def test_conflicting_allowed_sources_rejected(self) -> None:
        """允许来源值不一致时报冲突。"""
        decision = self._decide(
            Observation(
                facts=(
                    _fact("filename", "A"),
                    _fact("media", "B"),
                )
            )
        )
        self.assertEqual(decision.status, DecisionStatus.CONFLICT)
        self.assertEqual(decision.code, "conflict")
        self.assertIn("来源冲突", decision.reason)

    def test_required_source_missing(self) -> None:
        """缺少必要来源时返回 missing。"""
        decision = self._decide(
            Observation(facts=(_fact("filename", "A"),)),
            required=("media",),
        )
        self.assertEqual(decision.status, DecisionStatus.INSUFFICIENT)
        self.assertEqual(decision.code, "missing")
        self.assertIn("缺少必要来源：media", decision.reason)

    def test_required_source_failed(self) -> None:
        """必要来源失败时返回 failed。"""
        decision = self._decide(
            Observation(
                facts=(_fact("filename", "A"),),
                outcomes=(_outcome("media", "failed"),),
            ),
            required=("media",),
        )
        self.assertEqual(decision.status, DecisionStatus.INSUFFICIENT)
        self.assertEqual(decision.code, "failed")
        self.assertIn("必要来源失败：media", decision.reason)

    def test_required_source_present(self) -> None:
        """必要来源存在且值唯一时接受。"""
        decision = self._decide(
            Observation(
                facts=(
                    _fact("filename", "A"),
                    _fact("media", "A"),
                )
            ),
            allowed=("filename", "media"),
            required=("media",),
        )
        self.assertEqual(decision.status, DecisionStatus.ACCEPTED)
        self.assertEqual(decision.value, "A")

    def test_no_facts_is_insufficient(self) -> None:
        """没有任何事实时返回 insufficient。"""
        decision = self._decide(Observation())
        self.assertEqual(decision.status, DecisionStatus.INSUFFICIENT)
        self.assertEqual(decision.code, "insufficient")
        self.assertEqual(decision.reason, "没有可用事实")

    def test_wrong_subject_or_field_is_ignored(self) -> None:
        """只使用主体与字段都匹配的事实。"""
        decision = self._decide(
            Observation(
                facts=(
                    _fact("filename", "A", subject="/other"),
                    _fact("filename", "B", field="height"),
                )
            )
        )
        self.assertEqual(decision.status, DecisionStatus.INSUFFICIENT)

    def test_decision_value_must_match_status(self) -> None:
        """accepted 必须有值，其他状态不能带值。"""
        with self.assertRaisesRegex(ValueError, "accepted 判定必须有值"):
            Decision(
                subject="/a",
                field="title",
                value=None,
                status=DecisionStatus.ACCEPTED,
            )
        with self.assertRaisesRegex(ValueError, "未接受判定不能带值"):
            Decision(
                subject="/a",
                field="title",
                value="A",
                status=DecisionStatus.CONFLICT,
            )


if __name__ == "__main__":
    unittest.main()
