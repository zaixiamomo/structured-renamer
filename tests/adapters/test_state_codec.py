"""状态编解码往返、旧版迁移和损坏输入。来源：docs/CHANGELOG.md。"""

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sr.adapters.state_codec import StateCodec
from sr.application.batch import Batch
from sr.application.change import Change
from sr.application.gap import make_gap
from sr.application.ledger import Ledger


class StateCodecTest(unittest.TestCase):
    """验证账本 JSON 的可恢复性和错误边界。"""

    def _batch(self) -> Batch:
        """构造一条带缺口和决策的任务。"""
        from sr.application.answer import Answer

        root = Path.cwd()
        source = root / "a.txt"
        gap = make_gap(
            subject=str(source),
            field="title",
            code="missing",
            scope="policy|field=title|code=missing",
            reason="缺少必要来源：media",
            blocks=(str(source),),
        )
        return Batch(
            id="abc123",
            dir=root,
            direction="forward",
            status="planned",
            updated=datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
            changes=(
                Change(
                    source=source,
                    target=root / "b.txt",
                    temporary=None,
                    stamp=None,
                    gaps=(gap,),
                ),
            ),
            answers=(Answer(subject=str(source), field="title", value="A"),),
            rule_text="name: t",
        )

    def test_round_trip_preserves_batch_and_gap(self) -> None:
        """编码后解码保留任务、缺口和人工决策。"""
        codec = StateCodec()
        decoded = codec.decode(codec.encode(Ledger(batches=(self._batch(),))))
        batch = decoded.batches[0]
        self.assertEqual(batch.id, "abc123")
        self.assertEqual(batch.status, "planned")
        self.assertEqual(batch.rule_text, "name: t")
        self.assertEqual(batch.answers[0].value, "A")
        change = batch.changes[0]
        self.assertEqual(change.target, Path.cwd() / "b.txt")
        self.assertEqual(change.gaps[0].code, "missing")
        self.assertEqual(change.gaps[0].reason, "缺少必要来源：media")
        self.assertEqual(change.gaps[0].blocks, (str(Path.cwd() / "a.txt"),))

    def test_version_one_completed_migrates_to_applied(self) -> None:
        """旧版 completed 且已到临时路径的成员迁移为 applied。"""
        root = Path.cwd()
        document = {
            "version": 1,
            "ledger": {
                "batches": [
                    {
                        "id": "old",
                        "dir": str(root),
                        "direction": "forward",
                        "status": "completed",
                        "updated": "2024-01-02T03:04:05+00:00",
                        "changes": [
                            {
                                "source": str(root / "a.txt"),
                                "target": str(root / "b.txt"),
                                "temporary": str(root / ".sr-old.tmp"),
                                "stamp": None,
                                "error": None,
                                "gaps": [],
                            }
                        ],
                    }
                ],
                "redo_stack": [],
            },
        }
        decoded = StateCodec().decode(json.dumps(document))
        batch = decoded.batches[0]
        self.assertEqual(batch.status, "applied")
        self.assertTrue(batch.changes[0].applied)

    def test_unknown_version_rejected(self) -> None:
        """未知状态版本给出可行动错误。"""
        with self.assertRaisesRegex(ValueError, "不支持的状态版本"):
            StateCodec().decode(
                json.dumps(
                    {"version": 999, "ledger": {"batches": [], "redo_stack": []}}
                )
            )

    def test_invalid_json_rejected(self) -> None:
        """损坏的 JSON 直接失败。"""
        with self.assertRaises(ValueError):
            StateCodec().decode("{not json")

    def test_missing_ledger_rejected(self) -> None:
        """状态文档缺少 ledger 对象时失败。"""
        with self.assertRaisesRegex(TypeError, "ledger 必须是对象"):
            StateCodec().decode('{"version": 2}')

    def test_non_string_redo_entry_rejected(self) -> None:
        """redo 栈只能保存字符串标识。"""
        with self.assertRaisesRegex(TypeError, "redo_stack 必须是字符串"):
            StateCodec().decode(
                '{"version": 2, "ledger": {"batches": [], "redo_stack": [1]}}'
            )

    def test_non_boolean_applied_rejected(self) -> None:
        """v2 的 applied 必须是布尔值。"""
        document = {
            "version": 2,
            "ledger": {
                "batches": [
                    {
                        "id": "x",
                        "dir": str(Path.cwd()),
                        "direction": "forward",
                        "status": "planned",
                        "updated": "2024-01-02T03:04:05+00:00",
                        "changes": [
                            {
                                "source": str(Path.cwd() / "a.txt"),
                                "target": None,
                                "temporary": None,
                                "stamp": None,
                                "error": None,
                                "gaps": [],
                                "applied": "yes",
                            }
                        ],
                    }
                ],
                "redo_stack": [],
            },
        }
        with self.assertRaisesRegex(TypeError, "applied 必须是布尔值"):
            StateCodec().decode(json.dumps(document))

    def _change(self, **overrides) -> dict[str, object]:
        """构造默认改动对象。"""
        root = Path.cwd()
        change = {
            "source": str(root / "a.txt"),
            "target": None,
            "temporary": None,
            "stamp": None,
            "error": None,
            "gaps": [],
            "applied": False,
        }
        change.update(overrides)
        return change

    def _document(self, *, version: int = 2, **batch) -> dict[str, object]:
        """构造默认状态文档。"""
        root = Path.cwd()
        item = {
            "id": "x",
            "dir": str(root),
            "direction": "forward",
            "status": "planned",
            "updated": "2024-01-02T03:04:05+00:00",
            "changes": [self._change()],
        }
        item.update(batch)
        return {
            "version": version,
            "ledger": {"batches": [item], "redo_stack": []},
        }

    def test_document_must_be_object(self) -> None:
        """顶层必须是对象。"""
        with self.assertRaisesRegex(TypeError, "缺少对象"):
            StateCodec().decode("[]")

    def test_batches_must_be_list(self) -> None:
        """batches 必须是数组。"""
        with self.assertRaisesRegex(TypeError, "batches 必须是数组"):
            StateCodec().decode(
                json.dumps({"version": 2, "ledger": {"batches": {}, "redo_stack": []}})
            )

    def test_empty_id_rejected(self) -> None:
        """任务标识不能为空。"""
        with self.assertRaisesRegex(ValueError, "id 必须是非空字符串"):
            StateCodec().decode(json.dumps(self._document(id="")))

    def test_rule_text_must_be_string(self) -> None:
        """规则快照必须是字符串。"""
        with self.assertRaisesRegex(TypeError, "rule_text 必须是字符串"):
            StateCodec().decode(json.dumps(self._document(rule_text=1)))

    def test_invalid_direction_rejected(self) -> None:
        """方向只能是 forward/backward。"""
        with self.assertRaisesRegex(ValueError, "direction 必须是"):
            StateCodec().decode(json.dumps(self._document(direction="sideways")))

    def test_zulu_and_naive_datetime(self) -> None:
        """Z 时间可解析，无时区时间被拒绝。"""
        decoded = StateCodec().decode(
            json.dumps(self._document(updated="2024-01-02T03:04:05Z"))
        )
        self.assertIsNotNone(decoded.batches[0].updated.tzinfo)
        with self.assertRaisesRegex(ValueError, "时间必须包含时区"):
            StateCodec().decode(
                json.dumps(self._document(updated="2024-01-02T03:04:05"))
            )

    def test_stamp_pair_and_integer_validated(self) -> None:
        """快照的父/文件身份和大小必须合法。"""
        invalid_pair = self._change(
            stamp={
                "parent": [1, 2, 3],
                "file": [1, 2],
                "size": 1,
                "modified_ns": 1,
            }
        )
        with self.assertRaisesRegex(ValueError, "必须有两个整数"):
            StateCodec().decode(json.dumps(self._document(changes=[invalid_pair])))
        invalid_size = self._change(
            stamp={
                "parent": [1, 2],
                "file": [1, 2],
                "size": "1",
                "modified_ns": 1,
            }
        )
        with self.assertRaisesRegex(TypeError, "size 必须是整数"):
            StateCodec().decode(json.dumps(self._document(changes=[invalid_size])))

    def test_gaps_must_be_list(self) -> None:
        """gaps 必须是数组。"""
        with self.assertRaisesRegex(TypeError, "gaps 必须是数组"):
            StateCodec().decode(
                json.dumps(self._document(changes=[self._change(gaps={})]))
            )

    def test_version_one_running_and_invalid_status(self) -> None:
        """旧版 running 保留，非法状态被拒绝。"""
        running = StateCodec().decode(
            json.dumps(self._document(version=1, status="running"))
        )
        self.assertEqual(running.batches[0].status, "running")
        with self.assertRaisesRegex(ValueError, "status 必须是 running 或 completed"):
            StateCodec().decode(json.dumps(self._document(version=1, status="unknown")))

    def test_version_one_backward_completed_is_undone(self) -> None:
        """旧版 backward completed 迁移为 undone。"""
        decoded = StateCodec().decode(
            json.dumps(
                self._document(version=1, status="completed", direction="backward")
            )
        )
        self.assertEqual(decoded.batches[0].status, "undone")


if __name__ == "__main__":
    unittest.main()
