"""ffprobe 适配器的参数、输出和错误。"""

import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from sr.adapters.media_probe import FfprobeClient


class FfprobeConfigTest(unittest.TestCase):
    """验证探测客户端的构造参数。"""

    def test_valid_configuration(self) -> None:
        """合法参数可以构造。"""
        self.assertIsNotNone(FfprobeClient(executable="ffprobe", timeout=1.0))

    def test_invalid_executable_rejected(self) -> None:
        """可执行文件不能为空。"""
        for executable in ("", "   ", 1):
            with (
                self.subTest(executable=executable),
                self.assertRaisesRegex(ValueError, "可执行文件"),
            ):
                FfprobeClient(executable=executable)

    def test_invalid_timeout_rejected(self) -> None:
        """超时必须有限且为正。"""
        for timeout in (0, -1, float("inf"), float("nan")):
            with (
                self.subTest(timeout=timeout),
                self.assertRaisesRegex(ValueError, "超时"),
            ):
                FfprobeClient(timeout=timeout)


class FfprobeProbeTest(unittest.TestCase):
    """验证探测命令和输出解析。"""

    def test_probe_builds_expected_command(self) -> None:
        """命令选择普通视频流并读取宽高。"""
        run = Mock(
            return_value=subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout=json.dumps({"streams": [{"width": 1920, "height": 1080}]}),
                stderr="",
            )
        )
        with patch("sr.adapters.media_probe.subprocess.run", run):
            result = FfprobeClient(executable="ffprobe", timeout=2.5).probe("video.mkv")
        self.assertEqual(result, {"streams": [{"width": 1920, "height": 1080}]})
        args, kwargs = run.call_args
        command = args[0]
        self.assertEqual(command[0], "ffprobe")
        self.assertEqual(command[command.index("-select_streams") + 1], "V")
        self.assertEqual(
            command[command.index("-show_entries") + 1],
            "stream=codec_type,width,height",
        )
        self.assertEqual(
            command[command.index("-i") + 1], str(Path("video.mkv").absolute())
        )
        self.assertEqual(kwargs["timeout"], 2.5)
        self.assertTrue(kwargs["check"])
        self.assertEqual(kwargs["encoding"], "utf-8")

    def test_invalid_json_rejected(self) -> None:
        """ffprobe 输出不是 JSON 时报 ValueError。"""
        run = Mock(
            return_value=subprocess.CompletedProcess(
                args=[], returncode=0, stdout="not json", stderr=""
            )
        )
        with (
            patch("sr.adapters.media_probe.subprocess.run", run),
            self.assertRaises(ValueError),
        ):
            FfprobeClient().probe("video.mkv")

    def test_nonzero_exit_propagates(self) -> None:
        """ffprobe 非零退出保留 CalledProcessError。"""
        run = Mock(side_effect=subprocess.CalledProcessError(1, "ffprobe"))
        with (
            patch("sr.adapters.media_probe.subprocess.run", run),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            FfprobeClient().probe("video.mkv")

    def test_timeout_propagates(self) -> None:
        """探测超时保留 TimeoutExpired。"""
        run = Mock(side_effect=subprocess.TimeoutExpired("ffprobe", 1))
        with (
            patch("sr.adapters.media_probe.subprocess.run", run),
            self.assertRaises(subprocess.TimeoutExpired),
        ):
            FfprobeClient().probe("video.mkv")

    def test_empty_path_rejected(self) -> None:
        """空路径在调用 ffprobe 前拒绝。"""
        for path in ("", "   ", 1):
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(ValueError, "非空文件路径"),
            ):
                FfprobeClient().probe(path)


if __name__ == "__main__":
    unittest.main()
