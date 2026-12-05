"""页面契约测试：重设计后模板必须保留的 id / 标记 / 图表库引用。

对应计划 Task 1 / Task 3 / Task 4。这些断言是纯静态检查（不依赖 DuckDB 数据），
用于防止视觉重构误删 app.js 依赖的节点。

比计划原文更严的两处：
1. 必需的 id 在**渲染后的 HTML 里必须恰好出现一次**（重复 id 会让 app.js 取到错误的节点）；
2. hero 文案断言**渲染结果**而不只是 data-i18n 的 key（key 还在、译文丢了也要报错）。
"""

from __future__ import annotations

import re
from collections import Counter

from fastapi.testclient import TestClient

from btc_radar.api.app import create_app

INDEX_IDS = [
    "stage-panel",
    "stage-name",
    "stage-score",
    "stage-coverage",
    "stage-window",
    "stage-confidence",
    "stage-hint",
    "low-confidence",
    "hero-no-data",
    "evidence",
    "votes-body",
    "overview-chart",
    "overview-chart-price",
    "overview-chart-empty",
    "cards",
    "empty-state",
    "data-time",
]

DETAIL_IDS = [
    "detail-value",
    "detail-percentile",
    "detail-vote",
    "detail-weight",
    "detail-source",
    "detail-window",
    "detail-updated",
    "detail-status",
    "series-chart",
    "chart-empty",
    "short-window",
]

SETTINGS_IDS = (
    "sources-body",
    "config-weights",
    "config-count",
    "config-schema",
    "demo-readonly",
    "reload-config",
)

EN_HEADERS = {"accept-language": "en-US,en;q=0.9"}


def _client() -> TestClient:
    return TestClient(create_app(enable_ingest=False))


def _count_id(html: str, element_id: str) -> int:
    return len(re.findall(rf'\bid="{re.escape(element_id)}"', html))


def test_base_loads_lightweight_charts_not_chartjs() -> None:
    html = _client().get("/").text
    assert "lightweight-charts.standalone.production.js" in html
    assert "chart.umd.min.js" not in html


def test_base_keeps_demo_marker_and_data_time() -> None:
    html = _client().get("/").text
    assert 'data-demo="1"' in html or 'data-demo="0"' in html
    assert _count_id(html, "data-time") == 1


def test_index_keeps_all_required_ids() -> None:
    html = _client().get("/").text
    for element_id in INDEX_IDS:
        assert _count_id(html, element_id) == 1, f"id={element_id} 缺失或重复"


def test_detail_page_keeps_all_required_ids() -> None:
    html = _client().get("/indicator/ahr999").text
    for element_id in DETAIL_IDS:
        assert _count_id(html, element_id) == 1, f"id={element_id} 缺失或重复"
    assert "window.__SPEC__" in html


def test_settings_page_keeps_demo_marker_and_ids() -> None:
    html = _client().get("/settings").text
    assert 'data-demo="1"' in html or 'data-demo="0"' in html
    for element_id in SETTINGS_IDS:
        assert _count_id(html, element_id) == 1, f"id={element_id} 缺失或重复"


def test_no_duplicate_ids_within_a_page() -> None:
    """同一页面内 id 不得重复：重复会让 app.js 的 getElementById 取到错误的节点。

    跨页面重复是正常的（base.html 的 #toast 每页都有），所以只查页内。
    """
    client = _client()
    pages = {
        "index": client.get("/").text,
        "detail": client.get("/indicator/ahr999").text,
        "settings": client.get("/settings").text,
    }
    for page_name, html in pages.items():
        counts = Counter(re.findall(r'\bid="([^"]+)"', html))
        duplicates = {key: value for key, value in counts.items() if value > 1}
        assert duplicates == {}, f"{page_name} 存在重复 id: {duplicates}"


def test_index_has_hero_copy() -> None:
    html = _client().get("/").text
    # key 与译文都要在：只查 key 会让「译文被删」的回归漏网
    assert 'data-i18n="index.hero.title"' in html
    assert "现在，周期的哪一段" in html
    assert "BTC · 链上周期" in html
    # 巨型分数必须是 <strong>（设计 §9 语义要求）
    assert re.search(r'<strong class="hero__score" id="stage-score"', html)


def test_hero_copy_switches_to_english() -> None:
    html = _client().get("/", headers=EN_HEADERS).text
    assert "Where are we in the cycle?" in html
    assert "BTC · ON-CHAIN CYCLE" in html
    assert 'lang="en"' in html


def test_index_chart_host_is_div_not_canvas() -> None:
    html = _client().get("/").text
    assert 'id="overview-chart"' in html
    assert "<canvas" not in html
