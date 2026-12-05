"""DuckDB 缓存访问层（单写者：所有写操作经 `asyncio.Lock` 串行化）。

不依赖领域层与 provider；只做「存取」。
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from btc_radar.cache.schema import migrate
from btc_radar.providers.base import SourceStatus

PRICE_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "volume")


def _utc_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _as_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, pd.Timestamp):
        return value.date()
    return pd.Timestamp(value).date()


class DuckDBStore:
    """本地 DuckDB 缓存。

    Args:
        path: 数据库文件路径；`:memory:` 表示内存库（测试用）。
    """

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._conn: duckdb.DuckDBPyConnection | None = None
        self._write_lock = asyncio.Lock()

    # ------------------------------------------------------------------ 生命周期
    def open(self) -> DuckDBStore:
        """建立连接并执行迁移（幂等）。"""
        if self._conn is not None:
            return self
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = duckdb.connect(self.path)
        migrate(self._conn)
        return self

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    @property
    def conn(self) -> duckdb.DuckDBPyConnection:
        if self._conn is None:
            raise RuntimeError("DuckDBStore 尚未 open()")
        return self._conn

    # ------------------------------------------------------------------ 元信息
    async def get_meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM schema_meta WHERE key = ?", [key]).fetchone()
        return None if row is None else str(row[0])

    async def set_meta(self, key: str, value: str) -> None:
        async with self._write_lock:
            self.conn.execute(
                "INSERT INTO schema_meta (key, value) VALUES (?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                [key, value],
            )

    # ------------------------------------------------------------------ 价格
    async def upsert_price(
        self,
        frame: pd.DataFrame,
        symbol: str,
        source: str,
        fetched_at: datetime | None = None,
    ) -> int:
        """幂等写入日频 OHLCV；返回实际处理行数。"""
        if frame is None or frame.empty:
            return 0
        stamp = (fetched_at or _utc_naive()).replace(tzinfo=None)
        rows: list[tuple[Any, ...]] = []
        for idx, row in frame.iterrows():
            day = _as_date(idx if not isinstance(idx, tuple) else idx[0])
            rows.append(
                (
                    symbol,
                    day,
                    _float_or_none(row.get("open")),
                    _float_or_none(row.get("high")),
                    _float_or_none(row.get("low")),
                    _float_or_none(row.get("close")),
                    _float_or_none(row.get("volume")),
                    source,
                    stamp,
                )
            )
        records = pd.DataFrame(
            rows,
            columns=[
                "symbol",
                "date",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "source",
                "fetched_at",
            ],
        )
        async with self._write_lock:
            self._insert_frame(
                "_tmp_price",
                records,
                """
                INSERT INTO price_daily
                    (symbol, date, open, high, low, close, volume, source, fetched_at)
                SELECT symbol, date, open, high, low, close, volume, source, fetched_at
                FROM _tmp_price
                ON CONFLICT (symbol, date) DO UPDATE SET
                    open = excluded.open,
                    high = excluded.high,
                    low = excluded.low,
                    close = excluded.close,
                    volume = excluded.volume,
                    source = excluded.source,
                    fetched_at = excluded.fetched_at
                """,
            )
        return len(rows)

    async def read_price(
        self,
        symbol: str,
        start: date | None = None,
        end: date | None = None,
    ) -> pd.DataFrame:
        """读取价格序列，index 为升序 DatetimeIndex。"""
        sql = "SELECT date, open, high, low, close, volume FROM price_daily WHERE symbol = ?"
        params: list[Any] = [symbol]
        if start is not None:
            sql += " AND date >= ?"
            params.append(start)
        if end is not None:
            sql += " AND date <= ?"
            params.append(end)
        sql += " ORDER BY date"
        frame = self.conn.execute(sql, params).df()
        return _index_by_date(frame)

    async def price_range(self, symbol: str) -> tuple[date, date] | None:
        row = self.conn.execute(
            "SELECT min(date), max(date) FROM price_daily WHERE symbol = ?", [symbol]
        ).fetchone()
        if not row or row[0] is None or row[1] is None:
            return None
        return _as_date(row[0]), _as_date(row[1])

    # ------------------------------------------------------------------ 指标
    async def upsert_indicator(
        self,
        frame: pd.DataFrame,
        source: str,
        is_derived: bool = False,
        fetched_at: datetime | None = None,
    ) -> int:
        """写入指标宽表（index=date，columns=indicator_id），NaN 自动跳过。"""
        if frame is None or frame.empty:
            return 0
        stamp = (fetched_at or _utc_naive()).replace(tzinfo=None)
        rows: list[tuple[Any, ...]] = []
        for indicator_id in frame.columns:
            series = frame[indicator_id]
            for idx, value in series.items():
                if value is None or pd.isna(value):
                    continue
                rows.append(
                    (str(indicator_id), _as_date(idx), float(value), source, is_derived, stamp)
                )
        if not rows:
            return 0
        records = pd.DataFrame(
            rows,
            columns=["indicator_id", "date", "value", "source", "is_derived", "fetched_at"],
        )
        async with self._write_lock:
            self._insert_frame(
                "_tmp_indicator",
                records,
                """
                INSERT INTO indicator_series
                    (indicator_id, date, value, source, is_derived, fetched_at)
                SELECT indicator_id, date, value, source, is_derived, fetched_at
                FROM _tmp_indicator
                ON CONFLICT (indicator_id, date) DO UPDATE SET
                    value = excluded.value,
                    source = excluded.source,
                    is_derived = excluded.is_derived,
                    fetched_at = excluded.fetched_at
                """,
            )
        return len(rows)

    async def read_indicator(
        self,
        indicator_ids: Sequence[str],
        start: date | None = None,
        end: date | None = None,
    ) -> pd.DataFrame:
        """读取指标宽表（index=date，columns=indicator_id）。缺失指标返回全 NaN 列。"""
        ids = list(dict.fromkeys(indicator_ids))
        if not ids:
            return pd.DataFrame(index=pd.DatetimeIndex([], name="date"))
        placeholders = ",".join("?" for _ in ids)
        sql = (
            "SELECT indicator_id, date, value FROM indicator_series "
            f"WHERE indicator_id IN ({placeholders})"
        )
        params: list[Any] = list(ids)
        if start is not None:
            sql += " AND date >= ?"
            params.append(start)
        if end is not None:
            sql += " AND date <= ?"
            params.append(end)
        sql += " ORDER BY date"
        long = self.conn.execute(sql, params).df()
        if long.empty:
            return pd.DataFrame(index=pd.DatetimeIndex([], name="date"), columns=ids, dtype="float64")
        wide = long.pivot(index="date", columns="indicator_id", values="value")
        wide = wide.reindex(columns=ids)
        return _index_by_date(wide.reset_index())

    async def latest_indicator_dates(self, indicator_ids: Iterable[str]) -> dict[str, date]:
        ids = list(indicator_ids)
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        rows = self.conn.execute(
            "SELECT indicator_id, max(date) FROM indicator_series "
            f"WHERE indicator_id IN ({placeholders}) GROUP BY indicator_id",
            ids,
        ).fetchall()
        return {str(r[0]): _as_date(r[1]) for r in rows if r[1] is not None}

    async def latest_indicator_date(self, indicator_id: str) -> date | None:
        row = self.conn.execute(
            "SELECT max(date) FROM indicator_series WHERE indicator_id = ?", [indicator_id]
        ).fetchone()
        if not row or row[0] is None:
            return None
        return _as_date(row[0])

    # ------------------------------------------------------------------ 源状态 / 日志
    async def update_source_state(
        self,
        status: SourceStatus,
        attempted_at: datetime | None = None,
        *,
        success: bool = False,
    ) -> None:
        stamp = (attempted_at or _utc_naive()).replace(tzinfo=None)
        last_success = status.last_success_at
        if last_success is not None:
            last_success = last_success.replace(tzinfo=None)
        async with self._write_lock:
            self.conn.execute(
                """
                INSERT INTO source_state
                    (source, health, last_success_at, last_attempt_at, last_error, requests_last_hour)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (source) DO UPDATE SET
                    health = excluded.health,
                    last_success_at = COALESCE(excluded.last_success_at, source_state.last_success_at),
                    last_attempt_at = excluded.last_attempt_at,
                    last_error = excluded.last_error,
                    requests_last_hour = excluded.requests_last_hour
                """,
                [
                    status.name,
                    status.health,
                    last_success if success else None,
                    stamp,
                    status.last_error,
                    status.requests_last_hour,
                ],
            )

    async def get_source_state(self, source: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT source, health, last_success_at, last_attempt_at, last_error, requests_last_hour "
            "FROM source_state WHERE source = ?",
            [source],
        ).fetchone()
        if row is None:
            return None
        return {
            "source": row[0],
            "health": row[1],
            "last_success_at": row[2],
            "last_attempt_at": row[3],
            "last_error": row[4],
            "requests_last_hour": row[5],
        }

    async def list_source_state(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT source, health, last_success_at, last_attempt_at, last_error, requests_last_hour "
            "FROM source_state ORDER BY source"
        ).fetchall()
        return [
            {
                "source": r[0],
                "health": r[1],
                "last_success_at": r[2],
                "last_attempt_at": r[3],
                "last_error": r[4],
                "requests_last_hour": r[5],
            }
            for r in rows
        ]

    async def log_fetch(
        self,
        source: str,
        endpoint: str,
        *,
        status_code: int | None = None,
        latency_ms: int | None = None,
        cache_hit: bool = False,
        rows: int | None = None,
        error: str | None = None,
        ts: datetime | None = None,
    ) -> None:
        stamp = (ts or _utc_naive()).replace(tzinfo=None)
        async with self._write_lock:
            self.conn.execute(
                "INSERT INTO fetch_log (ts, source, endpoint, status_code, latency_ms, cache_hit, rows, error) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [stamp, source, endpoint, status_code, latency_ms, cache_hit, rows, error],
            )

    async def count_fetch(self, source: str | None = None, since: datetime | None = None) -> int:
        sql = "SELECT count(*) FROM fetch_log WHERE 1 = 1"
        params: list[Any] = []
        if source is not None:
            sql += " AND source = ?"
            params.append(source)
        if since is not None:
            sql += " AND ts >= ?"
            params.append(since.replace(tzinfo=None))
        row = self.conn.execute(sql, params).fetchone()
        return int(row[0]) if row else 0

    async def fetch_log(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT ts, source, endpoint, status_code, latency_ms, cache_hit, rows, error "
            "FROM fetch_log ORDER BY ts DESC LIMIT ?",
            [limit],
        ).fetchall()
        return [
            {
                "ts": r[0],
                "source": r[1],
                "endpoint": r[2],
                "status_code": r[3],
                "latency_ms": r[4],
                "cache_hit": r[5],
                "rows": r[6],
                "error": r[7],
            }
            for r in rows
        ]


    def _insert_frame(self, name: str, frame: pd.DataFrame, sql: str) -> None:
        """把 DataFrame 注册为临时视图并一次性写入（比逐行 executemany 快两个数量级）。"""
        prepared = frame.copy()
        if "date" in prepared.columns:
            prepared["date"] = pd.to_datetime(prepared["date"]).dt.date
        if "fetched_at" in prepared.columns:
            prepared["fetched_at"] = pd.to_datetime(prepared["fetched_at"])
        self.conn.register(name, prepared)
        try:
            self.conn.execute(sql)
        finally:
            self.conn.unregister(name)


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return float(value)


def _index_by_date(frame: pd.DataFrame) -> pd.DataFrame:
    """把 `date` 列转成 DatetimeIndex（升序、日粒度）。"""
    if frame.empty:
        index = pd.DatetimeIndex([], name="date")
        return pd.DataFrame(index=index, columns=[c for c in frame.columns if c != "date"])
    out = frame.copy()
    if "date" in out.columns:
        out["date"] = pd.to_datetime(out["date"]).dt.normalize()
        out = out.set_index("date")
    out.index = pd.DatetimeIndex(out.index).normalize()
    out.index.name = "date"
    return out.sort_index()
