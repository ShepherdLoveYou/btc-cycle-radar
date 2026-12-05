"""BGeometrics 免费档硬约束：真实 HTTP 请求数（含重试）≤ 10 次/小时。"""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import pytest

from btc_radar.providers.bgeometrics import BgeometricsSource
from btc_radar.providers.errors import SourceRateLimited
from openbb_bgeometrics.catalog import SERIES

START = date(2026, 12, 1)
END = date(2026, 12, 3)
SAMPLE = [{"d": "2026-12-02", "v": 1.5}]


class FakeResponse:
    def __init__(self, status_code: int, payload: Any) -> None:
        self.status_code = status_code
        self.headers: dict[str, str] = {}
        self._payload = payload

    def json(self) -> Any:
        return self._payload


class FakeClient:
    """记录每次真实 HTTP 调用；handler 收到 (第几次调用, url)。"""

    def __init__(self, handler: Any) -> None:
        self.handler = handler
        self.calls: list[str] = []

    async def __aenter__(self) -> FakeClient:
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    async def get(self, url: str, params: Any = None) -> FakeResponse:
        self.calls.append(url)
        return self.handler(len(self.calls), url)


async def _noop(_seconds: float) -> None:
    return None


def _source(client: FakeClient, *, limit: int = 10) -> BgeometricsSource:
    return BgeometricsSource(
        hourly_limit=limit,
        client_factory=lambda: client,  # type: ignore[arg-type]
        sleep=_noop,  # type: ignore[arg-type]
    )


async def test_ten_series_exactly_ten_http_calls() -> None:
    client = FakeClient(lambda _n, _url: FakeResponse(200, SAMPLE))
    batch = await _source(client).fetch_series(list(SERIES), START, END)
    assert len(client.calls) == 10
    assert batch.missing == {}
    assert batch.frame.shape[1] == 10


async def test_tenth_429_retry_consumes_token_and_stops() -> None:
    """前 9 个 200、第 10 个 429：重试前再扣令牌 → 配额耗尽，总 HTTP 仍 ≤10。"""

    def handler(n: int, _url: str) -> FakeResponse:
        return FakeResponse(200, SAMPLE) if n <= 9 else FakeResponse(429, [])

    client = FakeClient(handler)
    batch = await _source(client).fetch_series(list(SERIES), START, END)

    assert len(client.calls) <= 10
    assert len(client.calls) == 10
    assert SERIES and list(SERIES)[-1] in batch.missing


async def test_exhausted_bucket_makes_zero_http_calls() -> None:
    client = FakeClient(lambda _n, _url: FakeResponse(200, SAMPLE))
    source = _source(client)
    for _ in range(10):
        await source.bucket.acquire()

    with pytest.raises(SourceRateLimited) as excinfo:
        await source.fetch_series(list(SERIES), START, END)
    assert excinfo.value.code == "budget_exhausted"
    assert client.calls == []


async def test_network_error_is_not_retried() -> None:
    """断网类错误立即降级：10 个序列各 1 次调用，不会放大成 40 次。"""

    def handler(_n: int, _url: str) -> FakeResponse:
        raise httpx.ConnectError("blackhole")

    client = FakeClient(handler)
    batch = await _source(client).fetch_series(list(SERIES), START, END)
    assert len(client.calls) == 10
    assert len(batch.missing) == 10
