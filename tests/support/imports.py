"""源码 import 图分析，供分层与循环依赖测试使用。"""

import ast
from pathlib import Path
from typing import NamedTuple

SOURCE = Path(__file__).resolve().parents[2] / "sr"


class Module(NamedTuple):
    """一个源文件及其点分模块名。"""

    name: str
    path: Path


def modules(root: Path = SOURCE) -> tuple[Module, ...]:
    """列出包内全部模块。"""
    found: list[Module] = []
    for path in sorted(root.rglob("*.py")):
        parts = list(path.relative_to(root.parent).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        found.append(Module(".".join(parts), path))
    return tuple(found)


def module_name(path: Path, root: Path = SOURCE) -> str:
    """由文件路径生成点分模块名。"""
    parts = list(path.relative_to(root.parent).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


class _ImportVisitor(ast.NodeVisitor):
    """收集运行时导入，跳过 TYPE_CHECKING 分支。"""

    def __init__(self) -> None:
        self.names: set[str] = set()
        self._type_checking = 0

    def visit_If(self, node: ast.If) -> None:
        if _is_type_checking(node.test):
            self._type_checking += 1
            for child in node.body:
                self.visit(child)
            self._type_checking -= 1
            for child in node.orelse:
                self.visit(child)
        else:
            self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        if not self._type_checking:
            self.names.update(alias.name for alias in node.names)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if self._type_checking or not node.module:
            return
        self.names.add(node.module)
        for alias in node.names:
            self.names.add(f"{node.module}.{alias.name}")


def _is_type_checking(test: ast.expr) -> bool:
    """判断条件是否是 TYPE_CHECKING。"""
    if isinstance(test, ast.Name):
        return test.id == "TYPE_CHECKING"
    return isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"


def runtime_imports(path: Path) -> set[str]:
    """返回一个文件里的运行时 sr.* 导入目标。"""
    visitor = _ImportVisitor()
    visitor.visit(ast.parse(path.read_text(encoding="utf-8")))
    return {name for name in visitor.names if name == "sr" or name.startswith("sr.")}


def resolve(name: str, known: set[str]) -> str | None:
    """把导入名归约到已知模块。"""
    while name and name not in known:
        if "." not in name:
            return None
        name = name.rsplit(".", 1)[0]
    return name


def graph(root: Path = SOURCE) -> dict[str, set[str]]:
    """构建模块级 import 图。"""
    known = {item.name for item in modules(root)}
    result: dict[str, set[str]] = {}
    for item in modules(root):
        edges = {resolve(name, known) for name in runtime_imports(item.path)}
        result[item.name] = {edge for edge in edges if edge and edge != item.name}
    return result


def cycles(edges: dict[str, set[str]]) -> tuple[tuple[str, ...], ...]:
    """用 Tarjan 找出强连通分量。"""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: dict[str, bool] = {}
    stack: list[str] = []
    counter = [0]
    components: list[tuple[str, ...]] = []

    def visit(node: str) -> None:
        """深度优先访问并记录分量。"""
        index[node] = low[node] = counter[0]
        counter[0] += 1
        stack.append(node)
        on_stack[node] = True
        for target in edges.get(node, ()):
            if target not in index:
                visit(target)
                low[node] = min(low[node], low[target])
            elif on_stack.get(target):
                low[node] = min(low[node], index[target])
        if low[node] == index[node]:
            component: list[str] = []
            while True:
                current = stack.pop()
                on_stack[current] = False
                component.append(current)
                if current == node:
                    break
            if len(component) > 1:
                components.append(tuple(sorted(component)))

    for node in edges:
        if node not in index:
            visit(node)
    return tuple(sorted(components, key=len, reverse=True))
