"""DuckDB schema 与迁移（SCHEMA_VERSION = 1）。

价格宽表 + 指标长表（tidy）：新增指标零 DDL 迁移（US-7 存储侧保证）。
"""

from __future__ import annotations

import duckdb

SCHEMA_VERSION = "1"

DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS schema_meta (
        key   VARCHAR PRIMARY KEY,
        value VARCHAR NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS price_daily (
        symbol     VARCHAR NOT NULL,
        date       DATE    NOT NULL,
        open       DOUBLE,
        high       DOUBLE,
        low        DOUBLE,
        close      DOUBLE,
        volume     DOUBLE,
        source     VARCHAR NOT NULL,
        fetched_at TIMESTAMP NOT NULL,
        PRIMARY KEY (symbol, date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS indicator_series (
        indicator_id VARCHAR NOT NULL,
        date         DATE    NOT NULL,
        value        DOUBLE,
        source       VARCHAR NOT NULL,
        is_derived   BOOLEAN NOT NULL DEFAULT FALSE,
        fetched_at   TIMESTAMP NOT NULL,
        PRIMARY KEY (indicator_id, date)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_indicator_date ON indicator_series (indicator_id, date DESC)",
    """
    CREATE TABLE IF NOT EXISTS source_state (
        source             VARCHAR PRIMARY KEY,
        health             VARCHAR NOT NULL,
        last_success_at    TIMESTAMP,
        last_attempt_at    TIMESTAMP,
        last_error         VARCHAR,
        requests_last_hour INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS fetch_log (
        ts          TIMESTAMP NOT NULL,
        source      VARCHAR   NOT NULL,
        endpoint    VARCHAR   NOT NULL,
        status_code INTEGER,
        latency_ms  INTEGER,
        cache_hit   BOOLEAN   NOT NULL DEFAULT FALSE,
        rows        INTEGER,
        error       VARCHAR
    )
    """,
)


def migrate(conn: duckdb.DuckDBPyConnection) -> None:
    """建表并写入 schema 元信息（幂等）。"""
    for statement in DDL_STATEMENTS:
        conn.execute(statement)
    existing = conn.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    if existing and existing[0] != SCHEMA_VERSION:
        raise RuntimeError(
            f"数据库 schema 版本不兼容：文件为 {existing[0]}，程序期望 {SCHEMA_VERSION}。"
            "请备份并删除旧的 DuckDB 文件后重启。"
        )
    conn.execute(
        "INSERT INTO schema_meta (key, value) VALUES ('schema_version', ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        [SCHEMA_VERSION],
    )
    conn.execute(
        "INSERT INTO schema_meta (key, value) VALUES ('created_at', strftime(now(), '%Y-%m-%dT%H:%M:%SZ')) "
        "ON CONFLICT (key) DO NOTHING"
    )
