"""配置层回归：空字符串 bool 不得让启动崩溃（docker-compose 部署实测发现）。"""

from __future__ import annotations

import pytest

from btc_radar.config import Settings


def test_empty_demo_mode_is_false() -> None:
    """compose 未设置 DEMO_MODE 时传入空串 → 视为 False，不抛 ValidationError。"""
    settings = Settings(_env_file=None, DEMO_MODE="", ENABLE_INGEST="")
    assert settings.demo_mode is False
    assert isinstance(settings.enable_ingest, bool)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1", True), ("true", True), ("0", False), ("false", False), ("  ", False)],
)
def test_bool_parsing_still_works(raw: str, expected: bool) -> None:
    """原有真值/假值语义保持不变。"""
    assert Settings(_env_file=None, DEMO_MODE=raw).demo_mode is expected
