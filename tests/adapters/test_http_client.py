"""JSON HTTP 客户端的参数、缓存、限流和错误处理。"""

import json
import unittest
from unittest.mock import patch

from sr.adapters.http_client import JsonHttpClient


class _Response:
    """模拟 urllib 响应上下文。"""

    def __init__(self, payload: bytes) -> None:
        """保存响应体。"""
        self.payload = payload
        self.closed = False

    def __enter__(self) -> "_Response":  # noqa: PYI034 - 3.10 不支持 typing.Self
        """进入上下文。"""
        return self

    def __exit__(self, *exc_info: object) -> bool:
        """退出上下文并标记关闭。"""
        self.closed = True
        return False

    def read(self) -> bytes:
        """返回响应体。"""
        return self.payload


class _FakeUrlOpen:
    """记录请求并返回固定响应。"""

    def __init__(
        self,
        payload: object = None,
        error: Exception | None = None,
        *,
        raw: bytes | None = None,
    ) -> None:
        """保存响应或异常。"""
        self.payload = payload
        self.error = error
        self.raw = raw
        self.calls = []

    def __call__(self, request, timeout):
        """模拟 urlopen。"""
        self.calls.append(request)
        if self.error is not None:
            raise self.error
        if self.raw is not None:
            return _Response(self.raw)
        return _Response(json.dumps(self.payload).encode("utf-8"))


class _Clock:
    """可推进的单调时钟。"""

    def __init__(self) -> None:
        """从 0 开始。"""
        self.now = 0.0
        self.sleeps = []

    def monotonic(self) -> float:
        """返回当前时间。"""
        return self.now

    def sleep(self, seconds: float) -> None:
        """记录并推进时间。"""
        self.sleeps.append(seconds)
        self.now += seconds


class HttpClientConfigTest(unittest.TestCase):
    """验证客户端构造参数。"""

    def test_valid_configuration(self) -> None:
        """合法参数可以构造。"""
        client = JsonHttpClient(timeout=1.0, user_agent="test", min_interval=0.1)
        self.assertIsNotNone(client)

    def test_invalid_timeout_rejected(self) -> None:
        """超时必须有限且为正。"""
        for timeout in (0, -1, float("inf"), float("nan")):
            with (
                self.subTest(timeout=timeout),
                self.assertRaisesRegex(ValueError, "超时"),
            ):
                JsonHttpClient(user_agent="test", timeout=timeout)

    def test_invalid_user_agent_rejected(self) -> None:
        """User-Agent 必须是非空单行。"""
        for user_agent in ("", "   ", "a\nb", "a\rb"):
            with (
                self.subTest(user_agent=user_agent),
                self.assertRaisesRegex(ValueError, "User-Agent"),
            ):
                JsonHttpClient(user_agent=user_agent)

    def test_invalid_interval_rejected(self) -> None:
        """限流间隔必须有限且为正。"""
        for interval in (0, -1, float("inf"), float("nan")):
            with (
                self.subTest(interval=interval),
                self.assertRaisesRegex(ValueError, "查询间隔"),
            ):
                JsonHttpClient(user_agent="test", min_interval=interval)


class HttpClientRequestTest(unittest.TestCase):
    """验证请求构造、缓存和错误处理。"""

    def _client(self, *, min_interval: float = 0.001) -> JsonHttpClient:
        """构造测试客户端。"""
        return JsonHttpClient(
            timeout=3.0,
            user_agent="test-agent",
            min_interval=min_interval,
        )

    def test_request_is_sorted_json_post(self) -> None:
        """请求体按键排序，头部和超时正确。"""
        fake = _FakeUrlOpen({"ok": True})
        with (
            patch("sr.adapters.http_client.urlopen", fake),
            patch("sr.adapters.http_client.sleep"),
        ):
            result = self._client().post_json(
                "https://example.test/api",
                payload={"b": 2, "a": 1},
            )
        self.assertEqual(result, {"ok": True})
        request = fake.calls[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, "https://example.test/api")
        self.assertEqual(
            request.data,
            json.dumps(
                {"a": 1, "b": 2},
                ensure_ascii=False,
                sort_keys=True,
                allow_nan=False,
            ).encode("utf-8"),
        )
        headers = dict(request.header_items())
        self.assertEqual(headers["User-agent"], "test-agent")
        self.assertEqual(headers["Content-type"], "application/json")
        self.assertEqual(headers["Accept"], "application/json")

    def test_same_request_is_cached(self) -> None:
        """相同 URL 和请求体只发送一次。"""
        fake = _FakeUrlOpen({"items": [{"x": 1}]})
        with (
            patch("sr.adapters.http_client.urlopen", fake),
            patch("sr.adapters.http_client.sleep"),
        ):
            client = self._client()
            first = client.post_json("https://example.test/api", payload={"a": 1})
            first["items"].append({"x": 2})
            second = client.post_json("https://example.test/api", payload={"a": 1})
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(second, {"items": [{"x": 1}]})

    def test_different_payload_is_not_cached(self) -> None:
        """不同请求体分别发送。"""
        fake = _FakeUrlOpen({"ok": True})
        with (
            patch("sr.adapters.http_client.urlopen", fake),
            patch("sr.adapters.http_client.sleep"),
        ):
            client = self._client()
            client.post_json("https://example.test/api", payload={"a": 1})
            client.post_json("https://example.test/api", payload={"a": 2})
        self.assertEqual(len(fake.calls), 2)

    def test_new_batch_clears_cache(self) -> None:
        """新批次共享限流状态但使用独立缓存。"""
        fake = _FakeUrlOpen({"ok": True})
        with (
            patch("sr.adapters.http_client.urlopen", fake),
            patch("sr.adapters.http_client.sleep"),
        ):
            client = self._client()
            client.post_json("https://example.test/api", payload={"a": 1})
            batch = client.new_batch()
            batch.post_json("https://example.test/api", payload={"a": 1})
        self.assertEqual(len(fake.calls), 2)
        self.assertIsNot(client._cache, batch._cache)
        self.assertIs(client._endpoints, batch._endpoints)

    def test_os_error_is_cached(self) -> None:
        """网络错误在同一批次内不重复请求。"""
        fake = _FakeUrlOpen(error=OSError("offline"))
        with (
            patch("sr.adapters.http_client.urlopen", fake),
            patch("sr.adapters.http_client.sleep"),
        ):
            client = self._client()
            with self.assertRaises(OSError):
                client.post_json("https://example.test/api", payload={"a": 1})
            with self.assertRaises(OSError):
                client.post_json("https://example.test/api", payload={"a": 1})
        self.assertEqual(len(fake.calls), 1)

    def test_unexpected_error_is_not_cached(self) -> None:
        """非预期错误不写入缓存，允许重试。"""
        fake = _FakeUrlOpen(error=RuntimeError("boom"))
        with (
            patch("sr.adapters.http_client.urlopen", fake),
            patch("sr.adapters.http_client.sleep"),
        ):
            client = self._client()
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    client.post_json("https://example.test/api", payload={"a": 1})
        self.assertEqual(len(fake.calls), 2)

    def test_invalid_json_is_cached(self) -> None:
        """响应不是 JSON 时按 ValueError 处理并缓存。"""
        fake = _FakeUrlOpen(raw=b"not json")
        with (
            patch("sr.adapters.http_client.urlopen", fake),
            patch("sr.adapters.http_client.sleep"),
        ):
            client = self._client()
            for _ in range(2):
                with self.assertRaises(ValueError):
                    client.post_json("https://example.test/api", payload={"a": 1})
        self.assertEqual(len(fake.calls), 1)

    def test_nan_payload_rejected_before_request(self) -> None:
        """NaN 请求体在序列化时拒绝，不发送请求。"""
        fake = _FakeUrlOpen({"ok": True})
        with (
            patch("sr.adapters.http_client.urlopen", fake),
            patch("sr.adapters.http_client.sleep"),
            self.assertRaises(ValueError),
        ):
            self._client().post_json(
                "https://example.test/api",
                payload={"value": float("nan")},
            )
        self.assertEqual(fake.calls, [])

    def test_min_interval_sleeps_between_requests(self) -> None:
        """同一来源的第二次请求等待最小间隔。"""
        fake = _FakeUrlOpen({"ok": True})
        clock = _Clock()
        with (
            patch("sr.adapters.http_client.urlopen", fake),
            patch("sr.adapters.http_client.monotonic", clock.monotonic),
            patch("sr.adapters.http_client.sleep", clock.sleep),
        ):
            client = self._client(min_interval=1.0)
            client.post_json("https://example.test/api", payload={"a": 1})
            client.post_json("https://example.test/api", payload={"a": 2})
        self.assertEqual(clock.sleeps, [1.0])
        self.assertEqual(len(fake.calls), 2)


if __name__ == "__main__":
    unittest.main()
