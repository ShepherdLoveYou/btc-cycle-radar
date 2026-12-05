"""限流与重试（P0-08）。

- `TokenBucket`：滑动窗口配额，默认 10 次/小时（BGeometrics 免费档）。时钟可注入，测试不 sleep。
- `with_backoff`：指数退避 1s / 2s / 4s，最多 3 次重试（共 4 次尝试）。
  只对上游 429 重试；断网/5xx（`SourceUnavailable`）与配额耗尽立即失败降级。
  `before_attempt` 在每次尝试（含重试）前调用，用于令牌桶扣配额。
"""

from __future__ import annotations

import asyncio
import math
import time
from collections import deque
from collections.abc import Awaitable, Callable, Sequence

from btc_radar.providers.errors import SourceError, SourceRateLimited, SourceUnavailable

DEFAULT_RETRY_DELAYS: tuple[float, ...] = (1.0, 2.0, 4.0)


class TokenBucket:
    """滑动窗口令牌桶（并发安全）。

    语义：在任意 `per_seconds` 窗口内最多放行 `limit` 次 `acquire`。
    配额耗尽时**立即**抛 `SourceRateLimited`（不阻塞等待），由上层决定降级。
    """

    def __init__(
        self,
        limit: int = 10,
        per_seconds: float = 3600.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        source: str = "upstream",
    ) -> None:
        if limit < 1:
            raise ValueError("limit 必须 >= 1")
        if per_seconds <= 0:
            raise ValueError("per_seconds 必须 > 0")
        self.limit = limit
        self.per_seconds = float(per_seconds)
        self._clock = clock
        self._source = source
        self._stamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    def _purge(self, now: float) -> None:
        while self._stamps and now - self._stamps[0] >= self.per_seconds:
            self._stamps.popleft()

    def snapshot(self) -> int:
        """当前窗口内已用次数（不发请求，供健康检查展示）。"""
        self._purge(self._clock())
        return len(self._stamps)

    def reset(self) -> None:
        self._stamps.clear()

    async def acquire(self, n: int = 1) -> None:
        """占用 n 个配额；不足则抛 `SourceRateLimited`。"""
        if n < 1:
            raise ValueError("n 必须 >= 1")
        async with self._lock:
            now = self._clock()
            self._purge(now)
            if len(self._stamps) + n > self.limit:
                wait = 0
                if self._stamps:
                    wait = max(1, math.ceil(self.per_seconds - (now - self._stamps[0])))
                raise SourceRateLimited(
                    self._source,
                    "budget_exhausted",
                    retry_after=wait,
                    code="budget_exhausted",
                )
            for _ in range(n):
                self._stamps.append(now)


async def with_backoff[T](
    fn: Callable[[], Awaitable[T]],
    *,
    source: str,
    delays: Sequence[float] = DEFAULT_RETRY_DELAYS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    retry_on: tuple[type[SourceError], ...] = (SourceRateLimited,),
    before_attempt: Callable[[], Awaitable[None]] | None = None,
) -> T:
    """执行 `fn()`，只对**上游 429**做指数退避重试。

    - `before_attempt` 在每次尝试（含重试）前调用；BGeometrics 用它扣令牌，
      保证真实 HTTP 次数（含重试）不超过免费档 10 req/h。
    - `SourceRateLimited(code="budget_exhausted"/"quota")` 表示配额已耗尽，
      重试无意义，立即抛出；只有 `code="rate_limited"`（HTTP 429）才退避重试。
    - `SourceUnavailable`（断网 / 5xx / 超时）不重试，立即失败交给应用层降级缓存。
    - `delays` 为每次重试前的等待秒数；默认 1/2/4 秒，最多 3 次重试。
    """
    last: SourceError | None = None
    for attempt in range(len(delays) + 1):
        if attempt > 0:
            await sleep(float(delays[attempt - 1]))
        if before_attempt is not None:
            await before_attempt()
        try:
            return await fn()
        except retry_on as exc:  # noqa: PERF203 — 重试循环必须逐次捕获
            if isinstance(exc, SourceRateLimited) and exc.code != "rate_limited":
                raise
            last = exc
    if last is None:  # pragma: no cover — 防御性分支，delays 非空时不会走到
        raise SourceUnavailable(source, "retry_exhausted")
    raise last
