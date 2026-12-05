"""US-7：新增指标只需注册 + 改 YAML，不动 API / 前端核心代码。"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pandas as pd
import yaml
from fastapi.testclient import TestClient

from btc_radar.api.app import create_app
from btc_radar.cache.store import DuckDBStore
from btc_radar.config import PROJECT_ROOT, Settings
from btc_radar.domain import registry
from btc_radar.domain.models import IndicatorSpec
from tests.conftest import build_price_frame


def _dummy_compute(frame: pd.DataFrame, _params) -> pd.Series:
    return pd.Series(1.0, index=frame.index, dtype="float64")


def test_new_indicator_is_picked_up_without_api_changes(tmp_path: Path) -> None:
    registry.discover()
    spec = IndicatorSpec(
        id="dummy_indicator",
        category="sentiment",
        unit="ratio",
        precision=2,
        primary_source="derived",
        upstream_series=None,
        compute=_dummy_compute,
        requires=("price",),
        min_days=30,
        vote_basis="percentile",
    )
    registry.register_indicator(spec)

    raw = yaml.safe_load((PROJECT_ROOT / "config" / "weights.yaml").read_text(encoding="utf-8"))
    raw["indicators"]["dummy_indicator"] = {"weight": 0.01, "vote_basis": "percentile"}
    raw["indicators"]["ahr999"]["weight"] = 0.11
    weights_path = tmp_path / "weights_with_dummy.yaml"
    weights_path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")

    store = DuckDBStore(":memory:").open()
    asyncio.run(store.upsert_price(build_price_frame(), "BTC-USD", "mempool"))
    settings = Settings(
        data_dir=tmp_path,
        weights_path=weights_path,
        indicators_config_path=PROJECT_ROOT / "config" / "indicators.yaml",
        enable_ingest=False,
    )
    try:
        app = create_app(settings=settings, store=store, enable_ingest=False)
        with TestClient(app) as client:
            ids = [item["id"] for item in client.get("/api/v1/indicators").json()["data"]]
            assert "dummy_indicator" in ids

            payload = client.get("/api/v1/snapshot").json()
            cards = {card["id"]: card for card in payload["data"]["cards"]}
            assert "dummy_indicator" in cards
            assert cards["dummy_indicator"]["value"] is not None
            assert len(cards) == 11
            assert client.get("/api/v1/config").json()["data"]["indicator_count"] == 11
    finally:
        store.close()
        registry.clear()
