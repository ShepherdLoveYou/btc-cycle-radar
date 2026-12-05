"""实时价服务：读 EODHD 实时快照，带 TTL 缓存与失败降级。

设计要点：
- 图表轮询不应把有限的 EODHD 请求额度打满，因此进程内缓存 `ttl_s` 秒；
- 上游失败时返回缓存的旧值（标记 `stale=True`），绝不把原始异常透给浏览器；
- 未配置 key 时返回 `None`，由 API 层转成「无实时价」的契约响应。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from btc_radar.config import Settings
from btc_radar.constants import BTC_SYMBOL
from btc_radar.logging import get_logger
from btc_radar.providers.base import LivePrice
from btc_radar.providers.eodhd import EodhdPriceSource
from btc_radar.providers.errors import SourceError

logger = get_logger(__name__)


@dataclass(slots=True)
class LivePriceView:
    """带新鲜度标记的实时价视图。"""

    price: LivePrice
    stale: bool = False
    fetched_at: datetime | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.price.symbol,
            "price": self.price.price,
            "previous_close": self.price.previous_close,
            "change": self.price.change,
            "change_p": self.price.change_p,
            "as_of": self.price.as_of,
            "source": self.price.source,
            "stale": self.stale,
            "fetched_at": self.fetched_at,
        }


class LivePriceService:
    """EODHD 实时价读取器（TTL 缓存 + 失败兜底）。"""

    def __init__(self, settings: Settings, *, ttl_s: int = 60) -> None:
        self._settings = settings
        self._ttl = timedelta(seconds=max(1, ttl_s))
        self._source = EodhdPriceSource(
            api_key=settings.eodhd_api_key, timeout=settings.eodhd_timeout_s
        )
        self._cached: LivePriceView | None = None
        self._last_attempt: datetime | None = None

    async def get(self, *, force: bool = False) -> LivePriceView | None:
        if not self._source.available():
            return None
        now = datetime.now(UTC)
        if (
            not force
            and self._cached is not None
            and self._last_attempt is not None
            and now - self._last_attempt < self._ttl
        ):
            return self._cached
        self._last_attempt = now
        try:
            live = await self._source.fetch_live(BTC_SYMBOL)
        except SourceError as exc:
            # 上游异常只记短码，不回显 URL / 响应正文 / 凭证
            logger.warning("live_price_fetch_failed: %s", exc.short)
            if self._cached is None:
                return None
            self._cached = replace(self._cached, stale=True)
            return self._cached
        self._cached = LivePriceView(price=live, stale=False, fetched_at=datetime.now(UTC))
        return self._cached
