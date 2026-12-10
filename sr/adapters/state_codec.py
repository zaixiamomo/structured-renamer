import json
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from sr.application.answer import Answer
from sr.application.batch import Batch, Direction, TaskStatus, derive_status
from sr.application.change import Change, FileStamp
from sr.application.errors import StoredError
from sr.application.gap import Gap
from sr.application.ledger import Ledger


class StateCodec:
    """账本与 JSON 状态文档之间的转换。"""

    def encode(self, ledger: Ledger) -> str:
        """编码账本并校验其可恢复性。

        Args:
            ledger: 待保存的完整账本快照。
        Returns:
            保留 Unicode 的 JSON 状态文本。
        Raises:
            TypeError: 字段类型不符合状态约束。
            ValueError: 字段取值或账本关系不合法。
        """
        document = {"version": 3, "ledger": self._encode_ledger(ledger)}
        text = json.dumps(document, ensure_ascii=False, indent=2)
        self._decode_ledger(document["ledger"], version=3)
        return text

    def decode(self, text: str) -> Ledger:
        """解码并校验完整状态文档。

        Args:
            text: JSON 状态文本。
        Returns:
            恢复后的不可变账本；旧版全局事实会被忽略。
        Raises:
            TypeError: 文档或字段类型不符合状态约束。
            ValueError: JSON 语法、字段取值或账本关系不合法。
        """
        document = json.loads(text)
        if not isinstance(document, dict):
            raise TypeError("状态文件缺少对象")
        version = document.get("version", 1)
        if version not in (1, 2, 3):
            raise ValueError(f"不支持的状态版本：{version!r}")
        return self._decode_ledger(document.get("ledger"), version=version)

    def _encode_ledger(self, ledger: Ledger) -> dict[str, object]:
        """把账本转换为 JSON 对象。"""
        return {
            "batches": [self._encode_batch(batch) for batch in ledger.batches],
            "redo_stack": list(ledger.redo_stack),
        }

    def _encode_answer(self, answer: Answer) -> dict[str, object]:
        """把人工决策转换为 JSON 对象。"""
        return {
            "subject": answer.subject,
            "field": answer.field,
            "value": answer.value,
        }

    def _encode_batch(self, batch: Batch) -> dict[str, object]:
        """把任务转换为 JSON 对象。"""
        return {
            "id": batch.id,
            "dir": str(batch.dir),
            "direction": batch.direction,
            "status": batch.status,
            "updated": batch.updated.isoformat(),
            "rule_path": None if batch.rule_path is None else str(batch.rule_path),
            "rule_text": batch.rule_text,
            "rule_engine": batch.rule_engine,
            "answers": [self._encode_answer(answer) for answer in batch.answers],
            "changes": [self._encode_change(change) for change in batch.changes],
        }

    def _encode_change(self, change: Change) -> dict[str, object]:
        """把逐文件改动转换为 JSON 对象。"""
        return {
            "source": str(change.source),
            "target": None if change.target is None else str(change.target),
            "temporary": (None if change.temporary is None else str(change.temporary)),
            "stamp": None if change.stamp is None else self._encode_stamp(change.stamp),
            "error": self._encode_error(change.error),
            "gaps": [self._encode_gap(gap) for gap in change.gaps],
            "applied": change.applied,
        }

    def _encode_stamp(self, stamp: FileStamp) -> dict[str, object]:
        """把文件快照转换为 JSON 对象。"""
        return {
            "parent": list(stamp.parent),
            "file": list(stamp.file),
            "size": stamp.size,
            "modified_ns": stamp.modified_ns,
        }

    def _encode_gap(self, gap: Gap) -> dict[str, object]:
        """把未解决问题转换为 JSON 对象。"""
        return {
            "subject": gap.subject,
            "field": gap.field,
            "scope": gap.scope,
            "key": gap.key,
            "code": gap.code,
            "reason": gap.reason,
            "blocks": list(gap.blocks),
        }

    def _encode_error(self, error: Exception | None) -> dict[str, object] | None:
        """把异常归一为可序列化的类型、消息和文件错误信息。"""
        if error is None:
            return None
        stored = StoredError.from_error(error)
        document: dict[str, object] = {"type": stored.type_name, "message": str(stored)}
        if stored.stage is not None:
            document["stage"] = stored.stage
        if stored.cause_type is not None:
            document["cause_type"] = stored.cause_type
        return document

    def _decode_ledger(self, value: object, *, version: int) -> Ledger:
        """从 JSON 对象恢复账本。"""
        document = self._mapping(value, "ledger")
        batches = tuple(
            self._decode_batch(item, version=version)
            for item in self._list(document.get("batches"), "batches")
        )
        stack = tuple(
            self._string(item, "redo_stack")
            for item in self._list(document.get("redo_stack"), "redo_stack")
        )
        return Ledger(batches=batches, redo_stack=stack)

    def _decode_answer(self, value: object) -> Answer:
        """从 JSON 对象恢复人工决策。"""
        document = self._mapping(value, "answer")
        return Answer(
            subject=self._string(document.get("subject"), "answer.subject"),
            field=self._string(document.get("field"), "answer.field"),
            value=self._string(document.get("value"), "answer.value"),
        )

    def _decode_batch(self, value: object, *, version: int) -> Batch:
        """从 JSON 对象恢复任务。"""
        document = self._mapping(value, "batch")
        direction = self._direction(document.get("direction"))
        raw_status = document.get("status")
        changes = tuple(
            self._decode_change(
                item,
                version=version,
                legacy_forward=(
                    version == 1
                    and direction == "forward"
                    and raw_status == "completed"
                ),
            )
            for item in self._list(document.get("changes"), "changes")
        )
        status = self._decode_status(
            raw_status,
            direction=direction,
            changes=changes,
            version=version,
        )
        return Batch(
            id=self._string(document.get("id"), "id"),
            dir=Path(self._string(document.get("dir"), "dir")),
            direction=direction,
            status=status,
            updated=self._datetime(document.get("updated")),
            changes=changes,
            answers=tuple(
                self._decode_answer(item)
                for item in self._list(document.get("answers", []), "answers")
            ),
            rule_path=self._optional_path(document.get("rule_path"), "rule_path"),
            rule_text=self._text(document.get("rule_text", ""), "rule_text"),
            rule_engine=self._decode_engine(
                document.get("rule_engine"), version=version
            ),
        )

    def _decode_change(
        self,
        value: object,
        *,
        version: int,
        legacy_forward: bool,
    ) -> Change:
        """从 JSON 对象恢复逐文件改动。"""
        document = self._mapping(value, "change")
        error = self._decode_error(document.get("error"))
        temporary = self._optional_path(document.get("temporary"), "temporary")
        if version == 1:
            applied = legacy_forward and temporary is not None and error is None
        else:
            applied = self._boolean(document.get("applied", False), "applied")
        return Change(
            source=Path(self._string(document.get("source"), "source")),
            target=self._optional_path(document.get("target"), "target"),
            temporary=temporary,
            stamp=self._optional_stamp(document.get("stamp"), "stamp"),
            error=error,
            gaps=tuple(
                self._decode_gap(item)
                for item in self._list(document.get("gaps"), "gaps")
            ),
            applied=applied,
        )

    def _decode_stamp(self, value: object, name: str) -> FileStamp:
        """从 JSON 对象恢复文件快照。"""
        document = self._mapping(value, name)
        return FileStamp(
            parent=self._pair(document.get("parent"), f"{name}.parent"),
            file=self._pair(document.get("file"), f"{name}.file"),
            size=self._integer(document.get("size"), f"{name}.size"),
            modified_ns=self._integer(
                document.get("modified_ns"), f"{name}.modified_ns"
            ),
        )

    def _decode_gap(self, value: object) -> Gap:
        """从 JSON 对象恢复未解决问题。"""
        document = self._mapping(value, "gap")
        return Gap(
            subject=self._string(document.get("subject"), "gap.subject"),
            field=self._string(document.get("field"), "gap.field"),
            scope=self._string(document.get("scope"), "gap.scope"),
            key=self._string(document.get("key"), "gap.key"),
            code=self._string(document.get("code"), "gap.code"),
            reason=self._text(document.get("reason"), "gap.reason"),
            blocks=tuple(
                self._string(item, "gap.blocks")
                for item in self._list(document.get("blocks"), "blocks")
            ),
        )

    def _decode_error(self, value: object) -> StoredError | None:
        """从 JSON 对象恢复错误。"""
        if value is None:
            return None
        document = self._mapping(value, "error")
        return StoredError(
            self._string(document.get("type"), "error.type"),
            self._text(document.get("message"), "error.message"),
            stage=self._optional_text(document.get("stage"), "error.stage"),
            cause_type=self._optional_text(
                document.get("cause_type"), "error.cause_type"
            ),
        )

    def _decode_status(
        self,
        value: object,
        *,
        direction: Direction,
        changes: tuple[Change, ...],
        version: int,
    ) -> TaskStatus:
        """恢复任务状态；旧版 completed 状态按成员位置迁移。"""
        if version == 1:
            if value == "running":
                return "running"
            if value != "completed":
                raise ValueError("status 必须是 running 或 completed")
            if direction == "backward":
                return "undone"
            return derive_status(changes)
        if value not in ("planned", "partial", "applied", "undone", "running"):
            raise ValueError("未知任务状态")
        return value

    def _mapping(self, value: object, name: str) -> Mapping[str, object]:
        """要求对象是字符串键映射。"""
        if not isinstance(value, dict):
            raise TypeError(f"{name} 必须是对象")
        if any(not isinstance(key, str) for key in value):
            raise ValueError(f"{name} 的键必须是字符串")
        return value

    def _list(self, value: object, name: str) -> list[object]:
        """要求值是数组。"""
        if not isinstance(value, list):
            raise TypeError(f"{name} 必须是数组")
        return value

    def _string(self, value: object, name: str) -> str:
        """要求值是非空字符串。"""
        if not isinstance(value, str):
            raise TypeError(f"{name} 必须是字符串")
        if not value:
            raise ValueError(f"{name} 必须是非空字符串")
        return value

    def _text(self, value: object, name: str) -> str:
        """要求值是字符串，允许为空。"""
        if not isinstance(value, str):
            raise TypeError(f"{name} 必须是字符串")
        return value

    def _optional_text(self, value: object, name: str) -> str | None:
        """要求值是可空字符串。"""
        if value is None:
            return None
        return self._text(value, name)

    def _boolean(self, value: object, name: str) -> bool:
        """要求值是布尔值。"""
        if type(value) is not bool:
            raise TypeError(f"{name} 必须是布尔值")
        return value

    def _integer(self, value: object, name: str) -> int:
        """要求值是整数。"""
        if type(value) is not int:
            raise TypeError(f"{name} 必须是整数")
        return value

    def _pair(self, value: object, name: str) -> tuple[int, int]:
        """要求值是两个整数。"""
        items = self._list(value, name)
        if len(items) != 2:
            raise ValueError(f"{name} 必须有两个整数")
        return self._integer(items[0], name), self._integer(items[1], name)

    def _optional_path(self, value: object, name: str) -> Path | None:
        """要求值是可空路径字符串。"""
        if value is None:
            return None
        return Path(self._string(value, name))

    def _optional_stamp(self, value: object, name: str) -> FileStamp | None:
        """要求值是可空文件快照。"""
        if value is None:
            return None
        return self._decode_stamp(value, name)

    def _direction(self, value: object) -> Direction:
        """校验任务方向。"""
        if value not in ("forward", "backward"):
            raise ValueError("direction 必须是 forward 或 backward")
        return value

    def _decode_engine(self, value: object, *, version: int) -> str:
        """校验规则内核标记；旧版状态默认属于旧内核。"""
        if version < 3:
            return "legacy"
        if value is None:
            raise TypeError("rule_engine 必须是非空字符串")
        engine = self._string(value, "rule_engine")
        if engine not in ("legacy", "kernel"):
            raise ValueError(f"未知规则内核：{engine}")
        return engine

    def _datetime(self, value: object) -> datetime:
        """解析带时区的 ISO 时间。"""
        text = self._string(value, "updated")
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("时间必须包含时区")
        return parsed
