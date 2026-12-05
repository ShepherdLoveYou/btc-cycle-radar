"""快照 / 指标 / 数据源 / 配置 API 契约（T10）。"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from btc_radar.api.app import create_app
from btc_radar.cache.store import DuckDBStore
from btc_radar.config import Settings


def test_healthz(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_snapshot_returns_ten_cards_and_stage(client: TestClient) -> None:
    response = client.get("/api/v1/snapshot")
    assert response.status_code == 200
    payload = response.json()
    assert len(payload["data"]["cards"]) == 10
    stage = payload["data"]["stage"]
    assert stage["id"] in {"capitulation", "accumulation", "markup", "distribution", "euphoria"}
    assert -2.0 <= stage["score"] <= 2.0
    assert stage["confidence"] in {"high", "medium", "low"}
    assert len(stage["votes"]) == 10
    assert payload["meta"]["as_of"]
    assert payload["meta"]["config"]["indicator_count"] == 10


def test_stage_endpoint_matches_snapshot(client: TestClient) -> None:
    snapshot = client.get("/api/v1/snapshot").json()["data"]["stage"]
    stage = client.get("/api/v1/stage").json()["data"]
    assert stage["id"] == snapshot["id"]
    assert stage["score"] == snapshot["score"]


def test_indicators_metadata(client: TestClient) -> None:
    response = client.get("/api/v1/indicators")
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == 10
    ids = {item["id"] for item in data}
    assert "mvrv_z" in ids and "ahr999" in ids
    assert all("weight" in item and item["weight"] > 0 for item in data)


def test_indicator_detail_and_series(client: TestClient) -> None:
    detail = client.get("/api/v1/indicators/mvrv_z")
    assert detail.status_code == 200
    card = detail.json()["data"]["card"]
    assert card["id"] == "mvrv_z"
    assert card["value"] is not None

    series = client.get("/api/v1/indicators/mvrv_z/series?range=1y")
    assert series.status_code == 200
    payload = series.json()["data"]
    assert payload["range"] == "1y"
    assert payload["points"]
    assert payload["window"]["days"] > 0
    assert payload["thresholds"]["bands"]


def test_percentile_indicator_series_has_band(client: TestClient) -> None:
    payload = client.get("/api/v1/indicators/nupl/series?range=all").json()["data"]
    assert payload["thresholds"] is None
    assert payload["percentile_band"]["p90"] is not None


def test_unknown_indicator_returns_404(client: TestClient) -> None:
    response = client.get("/api/v1/indicators/not_a_real_indicator")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["type"] == "IndicatorNotFound"
    assert "mvrv_z" in body["error"]["detail"]["available"]


def test_unknown_sub_series_returns_400(client: TestClient) -> None:
    response = client.get("/api/v1/indicators/sopr/series?sub=weekly")
    assert response.status_code == 400
    assert response.json()["error"]["type"] == "InvalidParameter"


def test_bad_range_returns_422(client: TestClient) -> None:
    assert client.get("/api/v1/indicators/mvrv_z/series?range=10y").status_code == 422


def test_sources_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/sources")
    assert response.status_code == 200
    names = [item["name"] for item in response.json()["data"]]
    assert names == ["mempool", "bgeometrics", "eodhd"]
    eodhd = response.json()["data"][2]
    assert eodhd["requires_key"] is True
    assert eodhd["health"] == "unconfigured"


def test_config_and_reload(client: TestClient) -> None:
    config = client.get("/api/v1/config")
    assert config.status_code == 200
    assert config.json()["data"]["indicator_count"] == 10
    reload_response = client.post("/api/v1/config/reload")
    assert reload_response.status_code == 200


def test_i18n_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/i18n/en")
    assert response.status_code == 200
    assert response.json()["data"]["app.title"] == "BTC Cycle Radar"
    assert client.get("/api/v1/i18n/fr").status_code == 400


def test_pages_render(client: TestClient) -> None:
    assert client.get("/").status_code == 200
    assert client.get("/settings").status_code == 200
    assert client.get("/indicator/mvrv_z").status_code == 200
    missing = client.get("/indicator/nope")
    assert missing.status_code == 404
    assert ">detail.not_found<" not in missing.text
    assert "未找到该指标" in missing.text


def test_lang_query_and_cookie(client: TestClient) -> None:
    english = client.get("/?lang=en")
    assert english.status_code == 200
    assert 'lang="en"' in english.text
    client.cookies.set("lang", "en")
    assert 'lang="en"' in client.get("/").text


def test_missing_indicator_card_reports_reason(tmp_path) -> None:
    """只有价格、没有链上数据时：链上卡片 N/A + 原因，价格卡片正常。"""
    from tests.conftest import build_price_frame

    store = DuckDBStore(":memory:").open()
    import asyncio

    asyncio.run(store.upsert_price(build_price_frame(), "BTC-USD", "mempool", datetime.now(UTC)))
    settings = Settings(data_dir=tmp_path, enable_ingest=False)
    app = create_app(settings=settings, store=store, enable_ingest=False)
    with TestClient(app) as client:
        payload = client.get("/api/v1/snapshot").json()
        cards = {card["id"]: card for card in payload["data"]["cards"]}
        assert cards["mvrv_z"]["value"] is None
        assert cards["mvrv_z"]["missing_reason"] == "fetch_failed"
        assert cards["mayer"]["value"] is not None
    store.close()


def test_no_data_returns_503(tmp_path) -> None:
    store = DuckDBStore(":memory:").open()
    settings = Settings(data_dir=tmp_path, enable_ingest=False)
    app = create_app(settings=settings, store=store, enable_ingest=False)
    with TestClient(app) as client:
        response = client.get("/api/v1/snapshot")
        assert response.status_code == 503
        assert response.json()["error"]["type"] == "NoDataAvailable"
        # 页面仍可访问（空态）
        assert client.get("/").status_code == 200
    store.close()


def test_demo_mode_blocks_reload(tmp_path, seeded_store) -> None:
    settings = Settings(data_dir=tmp_path, enable_ingest=False, demo_mode=True)
    app = create_app(settings=settings, store=seeded_store, enable_ingest=False)
    with TestClient(app) as client:
        response = client.post("/api/v1/config/reload")
        assert response.status_code == 403
        assert response.json()["error"]["type"] == "DemoReadOnly"
        assert "max-age=300" in client.get("/").headers.get("cache-control", "")
        assert 'data-demo="1"' in client.get("/").text
