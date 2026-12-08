"""调用系统编辑器编辑临时文本。"""

import os
import shlex
import subprocess
import tempfile
from contextlib import suppress
from pathlib import Path


class EditorError(RuntimeError):
    """编辑器不可用或未正常退出。"""


def edit_text(text: str) -> str:
    """用系统编辑器打开文本，返回保存后的内容。

    Args:
        text: 初始文本。
    Returns:
        编辑器保存后的文本。
    Raises:
        EditorError: 找不到编辑器、编辑器异常退出或无法读取结果。
    """
    command = _editor_command()
    temporary = _write_temporary(text)
    try:
        try:
            result = subprocess.run([*command, str(temporary)], check=False)
        except FileNotFoundError as exc:
            raise EditorError(
                f"找不到编辑器：{command[0]}；请设置 SR_EDITOR 或 EDITOR"
            ) from exc
        if result.returncode != 0:
            raise EditorError(f"编辑器退出码 {result.returncode}，未保存更改")
        try:
            return temporary.read_text(encoding="utf-8")
        except OSError as exc:
            raise EditorError(f"无法读取编辑结果：{temporary}") from exc
    finally:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)


def _editor_command() -> list[str]:
    """读取编辑器命令，按平台提供默认值。"""
    raw = (
        os.environ.get("SR_EDITOR")
        or os.environ.get("VISUAL")
        or os.environ.get("EDITOR")
    )
    if raw is None or not raw.strip():
        raw = "notepad" if os.name == "nt" else "vi"
    if os.name == "nt":
        # Windows 的 shlex 非 POSIX 模式会保留引号，手动去掉包裹引号。
        parts = [part.strip('"') for part in shlex.split(raw, posix=False)]
    else:
        parts = shlex.split(raw)
    if not parts:
        raise EditorError("编辑器命令不能为空")
    return parts


def _write_temporary(text: str) -> Path:
    """把待编辑文本写入临时 YAML 文件。"""
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".yaml",
        prefix="sr-decisions-",
        delete=False,
    ) as handle:
        handle.write(text)
        return Path(handle.name)
