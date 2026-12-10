"""测试使用的端口假实现。"""

from collections.abc import Iterable, Mapping

from sr.adapters.legacy import ExtenderProvider, LegacyEngine
from sr.application.planner import Planner
from sr.application.protocols import FileSystem, RuleCodec, StateStore
from sr.application.service import RenameService
from sr.core.compilation.template import Delimiters
from sr.core.contracts.extender import Extender


class EmptyExtenders:
    """不提供任何扩展能力的测试端口。"""

    @property
    def extenders(self) -> Mapping[str, type[Extender]]:
        """返回空能力表。"""
        return {}

    def create_batch(self, required: Iterable[str]) -> Mapping[str, Extender]:
        """按能力名创建空实例表。"""
        return {}


def legacy_service(
    filesystem: FileSystem,
    codec: RuleCodec,
    store: StateStore,
    *,
    extenders: ExtenderProvider,
    delimiters: Delimiters,
    max_workers: int = 8,
) -> RenameService:
    """用旧内核引擎组装测试服务。"""
    engine = LegacyEngine(
        codec,
        extenders=extenders,
        delimiters=delimiters,
        max_workers=max_workers,
    )
    return RenameService(
        filesystem,
        codec,
        store,
        planner=Planner(filesystem, engine),
    )
