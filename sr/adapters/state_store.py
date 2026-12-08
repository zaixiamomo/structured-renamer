import os
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from tempfile import NamedTemporaryFile

from sr.adapters.state_codec import StateCodec
from sr.application.errors import ApplicationError
from sr.application.ledger import Ledger


class LocalStateStore:
    """使用全局锁和原子写入的本地账本存储。"""

    def __init__(self, directory: Path, codec: StateCodec) -> None:
        """展开并解析账本存储目录。"""
        self.directory = directory.expanduser().resolve()
        self._codec = codec

    def validate_target(self, directory: Path) -> None:
        """拒绝状态目录落入改名扫描范围。

        Args:
            directory: 待改名的扫描根目录。
        Raises:
            ApplicationError: 状态目录位于扫描根目录内。
        """
        canonical = directory.resolve()
        if self.directory == canonical or self.directory.is_relative_to(canonical):
            raise ApplicationError("状态目录不能放在待改名目录内")

    @contextmanager
    def lock(self) -> Iterator[None]:
        """获取全局进程锁，覆盖读取、移动和提交。

        Yields:
            持锁期间执行调用方逻辑。
        Raises:
            ApplicationError: 另一个 sr 进程正在使用状态。
        """
        self.directory.mkdir(parents=True, exist_ok=True)
        with (self.directory / "state.lock").open("a+b") as handle:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                # msvcrt 只能锁定文件中真实存在的字节。
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise ApplicationError(
                    "另一个 sr 命令正在使用状态，请稍后重试"
                ) from exc
            try:
                yield
            finally:
                handle.seek(0)
                if os.name == "nt":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle, fcntl.LOCK_UN)

    def load(self) -> Ledger:
        """持锁读取全局账本。

        Returns:
            从状态文件恢复的账本；状态文件不存在时返回空账本。
        Raises:
            ApplicationError: 状态文件损坏或格式非法。
            OSError: 状态文件无法读取。
        """
        path = self.directory / "state.json"
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return Ledger()
        try:
            return self._codec.decode(text)
        except (ValueError, TypeError, KeyError) as exc:
            raise ApplicationError(f"状态文件损坏或格式非法：{path}") from exc

    def save(self, ledger: Ledger) -> None:
        """校验编码结果后原子写入 state.json。

        Args:
            ledger: 待保存的完整账本。
        Raises:
            OSError: 写入或替换失败，原状态文件保持不变。
        """
        text = self._codec.encode(ledger)
        temporary = None
        try:
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.directory,
                prefix=".state-",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary = Path(handle.name)
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.directory / "state.json")
        finally:
            if temporary is not None:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)
