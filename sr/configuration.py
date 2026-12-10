import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from sr import __version__
from sr.model.delimiters import Delimiters

EngineName = Literal["kernel", "legacy"]


def default_state_directory() -> Path:
    """按平台返回状态目录，SR_STATE_DIR 优先。"""
    if override := os.environ.get("SR_STATE_DIR"):
        return Path(override)
    if os.name == "nt":
        return (
            Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
            / "structured-renamer"
        )
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/structured-renamer"
    return (
        Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
        / "structured-renamer"
    )


@dataclass(frozen=True)
class Configuration:
    """一次进程使用的不可变运行配置。"""

    state_dir: Path = field(default_factory=default_state_directory)
    max_workers: int = 8
    engine: EngineName = "kernel"

    # template
    template_open: str = "{"
    template_close: str = "}"

    # http
    http_timeout: float = 10.0
    http_min_interval: float = 1.0
    http_user_agent: str = (
        f"structured-renamer/{__version__} "
        "(+https://github.com/zaixiamomo/structured-renamer)"
    )

    # ffprobe
    ffprobe_executable: str = "ffprobe"
    ffprobe_timeout: float = 10.0

    def __post_init__(self) -> None:
        """启动时校验全局模板定界符与内核选择。"""
        Delimiters(self.template_open, self.template_close)
        if self.engine not in ("kernel", "legacy"):
            raise ValueError(f"未知规则内核：{self.engine}")

    @property
    def template_delimiters(self) -> Delimiters:
        """返回已校验的模板定界符。"""
        return Delimiters(self.template_open, self.template_close)
