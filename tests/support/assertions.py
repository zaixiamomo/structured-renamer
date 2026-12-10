"""测试共享的终态与缺口断言。"""

from sr.core.runtime.state import FileState
from tests.support.harness import gap_pairs, outcome


def assert_terminal(state: FileState) -> None:
    """断言单个文件恰好落在一种终态。"""
    kind = outcome(state)
    if kind == "pending":
        raise AssertionError(f"文件没有终态：{state.path}")
    if kind == "renamed" and (state.error is not None or state.gaps):
        raise AssertionError("有结果的文件不能同时带错误或缺口")


def assert_renamed(state: FileState, expected: str | None = None) -> None:
    """断言文件成功生成名称主体。"""
    assert_terminal(state)
    if outcome(state) != "renamed":
        raise AssertionError(f"期望改名，实际为 {outcome(state)}：{state.error}")
    if expected is not None and state.result != expected:
        raise AssertionError(f"期望名称 {expected!r}，实际 {state.result!r}")


def assert_blocked(
    state: FileState,
    expected: tuple[tuple[str, str], ...] | None = None,
) -> None:
    """断言文件因缺口被阻断。"""
    assert_terminal(state)
    if outcome(state) != "blocked":
        raise AssertionError(f"期望阻断，实际为 {outcome(state)}：{state.error}")
    if expected is not None and gap_pairs(state) != expected:
        raise AssertionError(f"期望缺口 {expected}，实际 {gap_pairs(state)}")


def assert_failed(state: FileState) -> None:
    """断言文件按普通失败处理。"""
    assert_terminal(state)
    if outcome(state) != "failed":
        raise AssertionError(f"期望失败，实际为 {outcome(state)}：{state.error}")


def assert_unmatched(state: FileState) -> None:
    """断言文件未匹配任何规则。"""
    assert_terminal(state)
    if outcome(state) != "unmatched":
        raise AssertionError(f"期望未匹配，实际为 {outcome(state)}：{state.error}")
    if state.gaps:
        raise AssertionError("未匹配不应生成缺口")
