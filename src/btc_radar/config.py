"""应用配置：`.env` / 环境变量 → 强类型 `Settings`。

设计要点（架构 §7.6）：
- 凭证只在此处读取，任何日志/响应都不得回显；
- 所有路径都有默认值，保证「零配置可跑」；
- 缺失 `EODHD_API_KEY` / `BGEOMETRICS_API_KEY` 不报错（可选增强）。
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """全局运行时配置。环境变量名不区分大小写，`.env` 自动加载。"""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- 基础 ----
    app_name: str = "BTC Cycle Radar"
    log_level: str = Field(default="INFO")
    demo_mode: bool = Field(default=False)
    tz_display: str = Field(default="UTC")

    # ---- 路径 ----
    data_dir: Path = Field(default=PROJECT_ROOT / "data")
    db_filename: str = Field(default="btc_radar.duckdb")
    weights_path: Path = Field(default=PROJECT_ROOT / "config" / "weights.yaml")
    indicators_config_path: Path = Field(default=PROJECT_ROOT / "config" / "indicators.yaml")
    templates_dir: Path = Field(default=PROJECT_ROOT / "templates")
    static_dir: Path = Field(default=PROJECT_ROOT / "static")
    i18n_dir: Path = Field(default=PROJECT_ROOT / "src" / "btc_radar" / "i18n")

    # ---- 凭证（可选）----
    eodhd_api_key: str | None = Field(default=None)
    bgeometrics_api_key: str | None = Field(default=None)

    # ---- 采集 ----
    enable_ingest: bool = Field(default=True)
    ingest_startup_timeout_s: int = Field(default=45, ge=0)
    refresh_check_interval_s: int = Field(default=3600, ge=1)
    refresh_stale_after_hours: int = Field(default=24, ge=1)
    price_history_start: date = Field(default=date(2018, 1, 1))
    onchain_history_start: date = Field(default=date(2022, 12, 3))
    bgeometrics_hourly_limit: int = Field(default=10, ge=1)
    mempool_timeout_s: float = Field(default=20.0, gt=0)
    bgeometrics_timeout_s: float = Field(default=20.0, gt=0)
    eodhd_timeout_s: float = Field(default=20.0, gt=0)

    # ---- 展示 ----
    default_lang: str = Field(default="zh")
    cache_control_demo: str = Field(default="public, max-age=300")

    @field_validator("demo_mode", "enable_ingest", mode="before")
    @classmethod
    def _empty_bool_is_false(cls, value: object) -> object:
        """兼容 `.env` / Docker Compose 中 `DEMO_MODE=` 这类空值。

        Pydantic 默认无法把空字符串解析为 bool；compose 未设置时传入 `""`
        会让容器启动即崩溃（部署实测发现）。空值一律视为 False。
        """
        if isinstance(value, str) and not value.strip():
            return False
        return value

    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, value: str) -> str:
        level = value.strip().upper()
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if level not in allowed:
            raise ValueError(f"LOG_LEVEL 必须是 {sorted(allowed)} 之一，收到 {value!r}")
        return level

    @field_validator("default_lang")
    @classmethod
    def _normalize_lang(cls, value: str) -> str:
        lang = value.strip().lower()
        if lang not in {"zh", "en"}:
            raise ValueError(f"DEFAULT_LANG 必须是 zh 或 en，收到 {value!r}")
        return lang

    @property
    def db_path(self) -> Path:
        """DuckDB 文件绝对路径。"""
        return Path(self.data_dir) / self.db_filename

    def ensure_dirs(self) -> None:
        """确保数据目录存在（Docker 卷挂载后首次启动）。"""
        Path(self.data_dir).mkdir(parents=True, exist_ok=True)

    def has_eodhd(self) -> bool:
        """是否配置了 EODHD key（决定是否进入价格降级链）。"""
        return bool(self.eodhd_api_key and self.eodhd_api_key.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程级单例（测试可直接构造 `Settings(...)` 覆盖）。"""
    return Settings()


def reset_settings_cache() -> None:
    """测试辅助：清空 `get_settings` 缓存。"""
    get_settings.cache_clear()
