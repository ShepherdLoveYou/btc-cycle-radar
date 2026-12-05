"""TokenBucket 与指数退避（P0-08 / T03）。"""

from __future__ import annotations

import pytest

from btc_radar.providers.base import OnChainSource, PriceSource
from btc_radar.providers.errors import (
    SourceAuthError,
    SourceError,
    SourceRateLimited,
    SourceSchemaError,
    SourceUnavailable,
)
from btc_radar.providers.throttle import TokenBucket, with_backoff


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


async def test_bucket_allows_limit_then_raises() -> None:
    clock = Clock()
    bucket = TokenBucket(limit=10, per_seconds=3600, clock=clock, source="bgeometrics")
    for _ in range(10):
        await bucket.acquire()
    assert bucket.snapshot() == 10
    with pytest.raises(SourceRateLimited) as excinfo:
        await bucket.acquire()
    assert excinfo.value.retry_after is not None
    assert excinfo.value.retry_after > 0


async def test_bucket_window_slides() -> None:
    clock = Clock()
    bucket = TokenBucket(limit=2, per_seconds=60, clock=clock)
    await bucket.acquire()
    await bucket.acquire()
    with pytest.raises(SourceRateLimited):
        await bucket.acquire()
    clock.advance(61)
    await bucket.acquire()
    assert bucket.snapshot() == 1


async def test_backoff_sequence_and_exhaustion() -> None:
    sleeps: list[float] = []
    gates: list[int] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def gate() -> None:
        gates.append(1)

    attempts = {"n": 0}

    async def always_429() -> None:
        attempts["n"] += 1
        raise SourceRateLimited("test", "HTTP 429")

    with pytest.raises(SourceRateLimited):
        await with_backoff(always_429, source="test", sleep=fake_sleep, before_attempt=gate)
    assert sleeps == [1.0, 2.0, 4.0]
    assert attempts["n"] == 4
    # 每次尝试（含 3 次重试）前都过一次令牌桶
    assert len(gates) == 4


async def test_backoff_recovers_on_transient_429() -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    calls = {"n": 0}

    async def flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise SourceRateLimited("test", "HTTP 429")
        return "ok"

    assert await with_backoff(flaky, source="test", sleep=fake_sleep) == "ok"
    assert sleeps == [1.0, 2.0]
    assert calls["n"] == 3


async def test_backoff_does_not_retry_unavailable() -> None:
    """断网 / 5xx 立即失败降级，不消耗退避时间（冷启动优化）。"""
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    calls = {"n": 0}

    async def down() -> str:
        calls["n"] += 1
        raise SourceUnavailable("test", "network down")

    with pytest.raises(SourceUnavailable):
        await with_backoff(down, source="test", sleep=fake_sleep)
    assert calls["n"] == 1
    assert sleeps == []


async def test_backoff_stops_on_budget_exhaustion() -> None:
    """配额耗尽不是可重试的 429，立即抛出。"""
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    calls = {"n": 0}

    async def exhausted() -> None:
        calls["n"] += 1
        raise SourceRateLimited("test", "budget", code="budget_exhausted")

    with pytest.raises(SourceRateLimited) as excinfo:
        await with_backoff(exhausted, source="test", sleep=fake_sleep)
    assert excinfo.value.code == "budget_exhausted"
    assert calls["n"] == 1
    assert sleeps == []


async def test_backoff_does_not_retry_auth_errors() -> None:
    calls = {"n": 0}

    async def unauthorized() -> None:
        calls["n"] += 1
        raise SourceAuthError("test", "HTTP 403")

    with pytest.raises(SourceAuthError):
        await with_backoff(unauthorized, source="test", sleep=_noop)
    assert calls["n"] == 1


async def _noop(_seconds: float) -> None:
    return None


def test_error_hierarchy() -> None:
    for exc_type in (SourceUnavailable, SourceRateLimited, SourceAuthError, SourceSchemaError):
        assert issubclass(exc_type, SourceError)
    assert SourceRateLimited("x", retry_after=30).retry_after == 30


def test_protocol_runtime_checkable() -> None:
    class MinimalPrice:
        name = "fake"
        capabilities = frozenset({"price"})
        requires_key = False

        def available(self) -> bool:
            return True

        async def fetch_daily(self, symbol, start, end):  # pragma: no cover - 结构占位
            raise NotImplementedError

        async def health(self):  # pragma: no cover - 结构占位
            raise NotImplementedError

    class MinimalOnChain(MinimalPrice):
        capabilities = frozenset({"onchain"})

        def series(self):  # pragma: no cover - 结构占位
            return {}

        async def fetch_series(self, series_ids, start, end):  # pragma: no cover
            raise NotImplementedError

    assert isinstance(MinimalPrice(), PriceSource)
    assert isinstance(MinimalOnChain(), OnChainSource)
    assert not isinstance(object(), PriceSource)
