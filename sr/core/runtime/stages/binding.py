from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from sr.core.compilation.extension import ExtensionCompiled
from sr.core.contracts.extender import Extender
from sr.core.contracts.system import check_system_bindings
from sr.core.runtime.context import PipelineContext
from sr.core.runtime.errors import PipelineError
from sr.core.runtime.evaluator import Evaluator
from sr.core.runtime.pipeline import PipelineStage
from sr.core.runtime.state import FileState
from sr.core.runtime.system import read_system_values


class BindingStage(PipelineStage):
    """校验批次并创建 Evaluator。"""

    def process(self, context: PipelineContext) -> None:
        """为已匹配分组的批次建立求值来源。

        Args:
            context: 已完成匹配和分组的运行上下文。
        Raises:
            PipelineError: 阶段顺序、能力声明或适用范围不符合契约。
        """
        if context.evaluator is not None:
            raise PipelineError("本批次已完成来源绑定")
        files = self._collect_files(context)
        self._validate_extenders(files, context.extenders)
        producers = self._select_producers(files, context.extenders)
        context.evaluator = Evaluator(
            files,
            extenders=context.extenders,
            producers=producers,
            manual_facts=context.facts,
        )

    def _collect_files(self, context: PipelineContext) -> Mapping[Path, FileState]:
        """收集已匹配且具有完整分组的文件快照。"""
        files: dict[Path, FileState] = {}
        for path, file in context.files.items():
            # 已有错误或未解决问题的成员跳过绑定，但仍保留在 files 中。
            if file.gaps:
                continue
            if file.rule is None:
                if file.error is None:
                    raise PipelineError("尚未完成匹配，请先执行 MatchingStage")
                continue
            if not file.group:
                raise PipelineError("尚未完成分组，请先执行 GroupingStage")
            for name in (*file.captures, *file.rule.producers):
                if not name.isidentifier():
                    raise PipelineError("捕获和生产目标必须是普通词段")
            files[path] = file
        return files

    def _validate_extenders(
        self, files: Mapping[Path, FileState], extenders: Mapping[str, Extender]
    ) -> None:
        """校验引用能力的实例、端口与系统字段声明。"""
        nodes = dict.fromkeys(
            node
            for file in files.values()
            for producers in file.rule.producers.values()
            for node in producers
        )
        for node in nodes:
            extender = extenders.get(node.name)
            if extender is None:
                raise PipelineError(f"缺少拓展运行实例：{node.name}")
            if not isinstance(extender, Extender):
                raise PipelineError(f"拓展绑定必须是 Extender：{node.name}")
            if (
                not isinstance(extender.input_ports, tuple)
                or not isinstance(extender.output_ports, tuple)
                or len(extender.input_ports) != len(node.inputs)
                or set(extender.input_ports) != set(node.inputs)
                or not set(node.outputs) <= set(extender.output_ports)
            ):
                raise PipelineError(f"拓展运行实例端口不匹配：{node.name}")
            check_system_bindings(extender.system_bindings)
            if any(
                not token.name.isidentifier()
                for token in (*node.inputs.values(), *node.outputs.values())
            ):
                raise PipelineError("拓展输入输出必须使用普通词段")

    def _select_producers(
        self, files: Mapping[Path, FileState], extenders: Mapping[str, Extender]
    ) -> Mapping[Path, Mapping[str, tuple[ExtensionCompiled, ...]]]:
        """按每个文件的适用范围筛选生产者。"""
        producers = {}
        for path, file in files.items():
            # 逐个能力读取系统字段并调用 supports()，只保留适用的生产者。
            applicable = {}
            names = dict.fromkeys(
                node.name
                for candidates in file.rule.producers.values()
                for node in candidates
            )
            for name in names:
                extender = extenders[name]
                try:
                    system_values = read_system_values(extender.system_bindings, file)
                    supported = extender.supports(system_values)
                    if type(supported) is not bool:
                        raise TypeError("Extender.supports 必须返回 bool")
                    applicable[name] = supported
                except PipelineError:
                    raise
                except Exception as exc:
                    raise PipelineError(
                        f"拓展适用范围判断失败：{path} 的 {name}"
                    ) from exc
            producers[path] = MappingProxyType(
                {
                    name: active
                    for name, candidates in file.rule.producers.items()
                    if (
                        active := tuple(
                            node for node in candidates if applicable[node.name]
                        )
                    )
                }
            )
        return MappingProxyType(producers)
