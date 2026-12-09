"""按需执行拓展并汇总组内来源共识。"""

from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from sr.core.compilation.extension import ExtensionCompiled
from sr.core.contracts.extender import Extender
from sr.core.contracts.values import TokenValue
from sr.core.resolution.fact import Fact, Observation, Outcome
from sr.core.runtime.errors import PipelineError
from sr.core.runtime.state import FileState
from sr.core.runtime.system import read_system_values

NodeKey = tuple[Path, ExtensionCompiled]


class BorrowError(ValueError):
    """组内借用来源求值失败。"""

    def __init__(self, name: str, failures: dict[Path, Exception]) -> None:
        """保存失败字段与各来源的异常。"""
        self.failures = MappingProxyType(dict(failures))
        super().__init__(
            f"借用字段 {name!r} 失败："
            + "; ".join(f"{path}: {error}" for path, error in failures.items())
        )


class Evaluator:
    """按需求值 ExtensionCompiled，并复用组内同名字段的共识值。"""

    def __init__(
        self,
        files: Mapping[Path, FileState],
        *,
        extenders: Mapping[str, Extender],
        producers: Mapping[Path, Mapping[str, tuple[ExtensionCompiled, ...]]],
        manual_facts: tuple[Fact, ...] = (),
    ) -> None:
        """建立批次或组内的求值缓存。

        Args:
            files: 绑定阶段的 FileState 快照；后续阶段更新不会回写这里。
            extenders: 能力名到实例的映射。
            producers: 各文件可用的输出词段到 ExtensionCompiled 候选的映射。
            manual_facts: 人工或外部补入的持久事实。
        """
        self.files = MappingProxyType(dict(files))
        self._extenders = MappingProxyType(dict(extenders))
        self._manual_facts = tuple(manual_facts)
        self.producers = MappingProxyType(
            {
                path: MappingProxyType(
                    {name: tuple(nodes) for name, nodes in member.items()}
                )
                for path, member in producers.items()
            }
        )
        self._results: dict[
            Path, dict[ExtensionCompiled, Mapping[str, TokenValue] | Exception]
        ] = {path: {} for path in self.files}
        self._raw_results: dict[
            Path, dict[ExtensionCompiled, Mapping[str, TokenValue] | Exception]
        ] = {path: {} for path in self.files}
        self._reachable: dict[tuple[Path, str], bool] = {}
        self._borrowed_paths: dict[
            tuple[int, tuple[Path, ...], str], tuple[Path, ...]
        ] = {}
        self._consensus: dict[tuple[tuple[Path, ...], str], TokenValue] = {}
        self._resolved: dict[Path, dict[str, TokenValue]] = {
            path: {} for path in self.files
        }

    def set_resolved(self, path: Path, name: str, value: TokenValue) -> None:
        """记录字段的最终判定值，后续求值优先使用。"""
        self._require_file(path)
        self._resolved[path][name] = value

    def has_source(self, path: Path, name: str) -> bool:
        """判断字段是否具有本地或组内来源。

        Args:
            path: 批次的成员路径。
            name: 待检查的字段名。
        Returns:
            存在持久事实、捕获值、生产者或可借用的组内来源时为 True。
        """
        return self._has_local_source(path, name) or bool(
            self._borrow_paths(path, name)
        )

    def observe(self, path: Path, name: str) -> Observation:
        """收集一个字段在各来源上的事实与终态。

        只执行该字段的生产者，复用已有缓存，不改变当前文件的最终值。
        单个来源失败只记录为 failed，不中断其他来源。

        Args:
            path: 批次的成员路径。
            name: 待观察的字段名。
        Returns:
            该字段的事实与来源终态。
        """
        file = self._require_file(path)
        observations = [
            self._observe_capture(path, name),
            self._observe_producers(path, name),
        ]
        if file.captures.get(name) is None and not self.producers[path].get(name, ()):
            observations.append(self._observe_group(path, name))
        observations.append(self._observe_manual(path, name))
        facts = tuple(
            fact for observation in observations for fact in observation.facts
        )
        outcomes = tuple(
            outcome for observation in observations for outcome in observation.outcomes
        )
        if not facts and not outcomes:
            outcomes = (
                Outcome(
                    subject=str(path), field=name, status="missing", source="filename"
                ),
            )
        return Observation(facts=facts, outcomes=outcomes)

    def can_produce(self, path: Path, name: str) -> bool:
        """判断字段是否可完整生产。

        Args:
            path: 批次的成员路径。
            name: 待检查的字段名。
        Returns:
            依赖链闭合且无循环时为 True；结果按文件与字段缓存。
        Raises:
            PipelineError: path 不属于已绑定成员。
            NotImplementedError: 同一字段存在多个生产者。
        """
        key = (path, name)
        if key not in self._reachable:
            self._reachable[key] = self._can_produce_token(path, name, active=set())
        return self._reachable[key]

    def require(self, path: Path, name: str) -> TokenValue:
        """取得字段值，必要时执行拓展或借用组内来源。

        Args:
            path: 批次的成员路径。
            name: 待求值的字段名。
        Returns:
            本地持久事实、捕获、生产者输出或组内一致的 TokenValue。
        Raises:
            KeyError: 字段没有任何来源。
            ValueError: 组内值冲突或存在循环依赖。
            BorrowError: 一个或多个借用来源求值失败。
            NotImplementedError: 同一字段存在多个生产者。
            PipelineError: path 不属于已绑定成员。
        """
        return self._require_token(path, name, active=set())

    def _require_file(self, path: Path) -> FileState:
        """读取绑定时的 FileState，未知成员抛 PipelineError。"""
        try:
            return self.files[path]
        except KeyError as exc:
            raise PipelineError("文件尚未完成来源绑定") from exc

    def _has_local_source(self, path: Path, name: str) -> bool:
        """根据持久事实、捕获或生产者声明判断本地来源，不执行求值。"""
        file = self._require_file(path)
        return (
            bool(self._manual_facts_for(path, name))
            or name in file.captures
            or bool(self.producers[path].get(name))
        )

    def _manual_facts_for(self, path: Path, name: str) -> tuple[Fact, ...]:
        """返回匹配主体与字段的持久事实。"""
        subject = str(path)
        return tuple(
            fact
            for fact in self._manual_facts
            if fact.subject == subject and fact.field == name
        )

    def _borrow_paths(self, path: Path, name: str) -> tuple[Path, ...]:
        """按同一 RuleCompiled 和 group 查找真实来源，排除当前成员。"""
        file = self._require_file(path)
        # RuleCompiled 含不可哈希字段，用 id 区分规则实例。
        key = (id(file.rule), file.group, name)
        if key not in self._borrowed_paths:
            self._borrowed_paths[key] = tuple(
                member
                for member in dict.fromkeys(file.group)
                if member in self.files
                and self.files[member].rule is file.rule
                and self._has_local_source(member, name)
            )

        return tuple(member for member in self._borrowed_paths[key] if member != path)

    def _observe_capture(self, path: Path, name: str) -> Observation:
        """收集文件名捕获提供的事实。"""
        subject = str(path)
        facts: list[Fact] = []
        outcomes: list[Outcome] = []
        capture = self._require_file(path).captures.get(name)
        if capture is not None:
            facts.append(
                Fact(
                    subject=subject,
                    field=name,
                    value=capture.value,
                    source="filename",
                )
            )
            outcomes.append(
                Outcome(
                    subject=subject,
                    field=name,
                    status="produced",
                    source="filename",
                )
            )
        return Observation(facts=tuple(facts), outcomes=tuple(outcomes))

    def _observe_producers(self, path: Path, name: str) -> Observation:
        """收集拓展生产者的事实及失败终态。"""
        subject = str(path)
        facts: list[Fact] = []
        outcomes: list[Outcome] = []
        producers = self.producers[path].get(name, ())
        for node in producers:
            try:
                result = self._raw_node(path, node, active=set())
            except PipelineError:
                raise
            except Exception as exc:  # noqa: BLE001 - 单来源失败必须保留为终态
                outcomes.append(
                    Outcome(
                        subject=subject,
                        field=name,
                        status="failed",
                        source=node.name,
                        reason=str(exc),
                    )
                )
                continue
            token_value = result.get(name)
            if token_value is not None:
                facts.append(
                    Fact(
                        subject=subject,
                        field=name,
                        value=token_value.value,
                        source=node.name,
                    )
                )
                outcomes.append(
                    Outcome(
                        subject=subject,
                        field=name,
                        status="produced",
                        source=node.name,
                    )
                )
        return Observation(facts=tuple(facts), outcomes=tuple(outcomes))

    def _observe_group(self, path: Path, name: str) -> Observation:
        """收集组内借用的事实及失败终态。"""
        subject = str(path)
        facts: list[Fact] = []
        outcomes: list[Outcome] = []
        for member in self._borrow_paths(path, name):
            try:
                token_value = self._require_token(member, name, active=set())
            except PipelineError:
                raise
            except Exception as exc:  # noqa: BLE001 - 单来源失败必须保留为终态
                outcomes.append(
                    Outcome(
                        subject=subject,
                        field=name,
                        status="failed",
                        source="group",
                        reason=f"{member}: {exc}",
                    )
                )
                continue
            facts.append(
                Fact(
                    subject=subject,
                    field=name,
                    value=token_value.value,
                    source="group",
                )
            )
            outcomes.append(
                Outcome(
                    subject=subject,
                    field=name,
                    status="produced",
                    source="group",
                )
            )
        return Observation(facts=tuple(facts), outcomes=tuple(outcomes))

    def _observe_manual(self, path: Path, name: str) -> Observation:
        """收集匹配主体和字段的持久事实。"""
        subject = str(path)
        facts: list[Fact] = []
        outcomes: list[Outcome] = []
        for fact in self._manual_facts_for(path, name):
            facts.append(fact)
            outcomes.append(
                Outcome(
                    subject=subject,
                    field=name,
                    status="produced",
                    source=fact.source,
                )
            )
        return Observation(facts=tuple(facts), outcomes=tuple(outcomes))

    def _can_produce_token(self, path: Path, name: str, active: set[NodeKey]) -> bool:
        """递归检查字段的生产者输入是否都能生产。"""
        file = self._require_file(path)
        if self._manual_facts_for(path, name):
            return True
        if name in file.captures:
            return True
        producers = self.producers[path].get(name, ())
        if not producers:
            sources = self._borrow_paths(path, name)
            return bool(sources) and all(
                self._can_produce_token(member_path, name, active)
                for member_path in sources
            )
        if len(producers) != 1:
            raise NotImplementedError(f"尚未支持多个生产者：{path} 的 {name!r}")
        node = producers[0]
        key = (path, node)
        # active 是当前依赖链，重复出现即存在循环。
        if key in active:
            return False
        active.add(key)
        try:
            return all(
                self._can_produce_token(path, token.name, active)
                for token in node.inputs.values()
            )
        finally:
            active.remove(key)

    def _require_token(
        self,
        path: Path,
        name: str,
        active: set[NodeKey],
    ) -> TokenValue:
        """实现 require 的递归求值，并用 active 检测节点循环。"""
        file = self._require_file(path)
        resolved = self._resolved[path].get(name)
        if resolved is not None:
            return resolved
        manual = self._manual_facts_for(path, name)
        if manual:
            values = {fact.value for fact in manual}
            if len(values) != 1:
                pairs = ", ".join(
                    f"{fact.source}={fact.value}"
                    for fact in sorted(manual, key=lambda fact: fact.source)
                )
                raise ValueError(f"字段 {name!r} 的持久事实冲突：{pairs}")
            value = next(iter(values))
            return TokenValue(value=value, raw=value, operations=())
        if name in file.captures:
            return file.captures[name]
        producers = self.producers[path].get(name, ())
        if not producers:
            return self._borrow_token(path, name, active)
        if len(producers) != 1:
            raise NotImplementedError(f"尚未支持多个生产者：{path} 的 {name!r}")
        result = self._require_node(path, producers[0], active)
        return result[name]

    def _borrow_token(self, path: Path, name: str, active: set[NodeKey]) -> TokenValue:
        """在组内其他成员中求值并验证值一致。"""
        member_paths = self._borrow_paths(path, name)
        if not member_paths:
            raise KeyError(f"缺少 token：{path} 的 {name!r}")
        key = (member_paths, name)
        if key in self._consensus:
            return self._consensus[key]
        values: list[TokenValue] = []
        failures: dict[Path, Exception] = {}
        for member_path in member_paths:
            try:
                values.append(self._require_token(member_path, name, active))
            except PipelineError:
                raise
            except Exception as exc:
                failures[member_path] = exc
        if failures:
            raise BorrowError(name, failures) from next(iter(failures.values()))
        # 只比较计算值；raw 和加工链沿用首个来源。
        first = values[0]
        if any(value.value != first.value for value in values[1:]):
            raise ValueError(f"组内字段 {name!r} 的真实来源值冲突：{member_paths}")
        self._consensus[key] = first
        return first

    def _require_node(
        self,
        path: Path,
        node: ExtensionCompiled,
        active: set[NodeKey],
    ) -> Mapping[str, TokenValue]:
        """执行生产者节点并合并到当前文件已有值。"""
        cached = self._results[path].get(node)
        if isinstance(cached, Exception):
            raise cached
        if cached is not None:
            return cached
        raw = self._raw_node(path, node, active)
        # 已完成的拓展输出可以继续供后续节点使用，但同名值必须一致。
        available = dict(self.files[path].captures)
        for result in self._results[path].values():
            if not isinstance(result, Exception):
                for name, value in result.items():
                    available.setdefault(name, value)
        completed: dict[str, TokenValue] = {}
        for name, value in raw.items():
            existing = available.get(name)
            if existing is not None:
                if existing.value != value.value:
                    raise ValueError(f"拓展输出 token {name!r} 与已有值冲突")
                completed[name] = existing
            else:
                completed[name] = value
        merged = MappingProxyType(completed)
        self._results[path][node] = merged
        return merged

    def _raw_node(
        self,
        path: Path,
        node: ExtensionCompiled,
        active: set[NodeKey],
    ) -> Mapping[str, TokenValue]:
        """执行生产者节点并缓存未经冲突合并的输出。"""
        results = self._raw_results[path]
        cached = results.get(node)
        # 失败结果也缓存，避免重复执行带副作用的拓展。
        if isinstance(cached, Exception):
            raise cached
        if cached is not None:
            return cached
        key = (path, node)
        if key in active:
            outputs = ", ".join(token.name for token in node.outputs.values())
            raise ValueError(f"拓展循环依赖：{path}，输出 {outputs}")
        active.add(key)
        try:
            token_values = {
                token.name: self._require_token(path, token.name, active)
                for token in node.inputs.values()
            }
            result = self._execute_node(path, node, token_values)
        except PipelineError:
            raise
        except Exception as exc:
            results[node] = exc
            raise
        else:
            results[node] = result
            return result
        finally:
            active.remove(key)

    def _execute_node(
        self,
        path: Path,
        node: ExtensionCompiled,
        token_values: Mapping[str, TokenValue],
    ) -> Mapping[str, TokenValue]:
        """执行单个拓展并返回原始输出。"""
        extender = self._extenders[node.name]
        system_values = read_system_values(extender.system_bindings, self.files[path])
        return node.execute(token_values, extender, system_values)
