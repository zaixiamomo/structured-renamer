"""运行配置的默认值和状态目录覆盖。"""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from sr.configuration import Configuration, default_state_directory


class ConfigurationTest(unittest.TestCase):
    """验证配置数据类和状态目录来源。"""

    def test_state_directory_override(self) -> None:
        """SR_STATE_DIR 优先于平台默认值。"""
        with patch.dict(os.environ, {"SR_STATE_DIR": "/tmp/sr-state"}, clear=True):
            self.assertEqual(default_state_directory(), Path("/tmp/sr-state"))

    def test_default_state_directory_is_absolute(self) -> None:
        """没有覆盖时返回绝对目录。"""
        with patch.dict(os.environ, {"SR_STATE_DIR": ""}):
            self.assertTrue(default_state_directory().is_absolute())

    def test_configuration_defaults(self) -> None:
        """配置默认值符合运行约定。"""
        configuration = Configuration()
        self.assertEqual(configuration.http_timeout, 10.0)
        self.assertEqual(configuration.http_min_interval, 1.0)
        self.assertEqual(configuration.ffprobe_executable, "ffprobe")
        self.assertEqual(configuration.ffprobe_timeout, 10.0)
        self.assertEqual(configuration.max_workers, 8)
        self.assertEqual(configuration.template_open, "{")
        self.assertEqual(configuration.template_close, "}")
        self.assertIn("structured-renamer/", configuration.http_user_agent)

    def test_template_delimiters_must_differ(self) -> None:
        """全局模板定界符不能相同。"""
        with self.assertRaisesRegex(ValueError, "定界符不能相同"):
            Configuration(template_open="<", template_close="<")

    def test_template_delimiters_property(self) -> None:
        """配置提供已校验的定界符结构。"""
        configuration = Configuration(template_open="<", template_close=">")
        self.assertEqual(configuration.template_delimiters.open, "<")
        self.assertEqual(configuration.template_delimiters.close, ">")

    def test_windows_default_uses_localappdata(self) -> None:
        """Windows 默认目录取 LOCALAPPDATA。"""
        with (
            patch("sr.configuration.os.name", "nt"),
            patch.dict(
                os.environ,
                {"LOCALAPPDATA": "C:\\Local", "SR_STATE_DIR": ""},
            ),
        ):
            self.assertEqual(
                default_state_directory(),
                Path("C:\\Local") / "structured-renamer",
            )


if __name__ == "__main__":
    unittest.main()
