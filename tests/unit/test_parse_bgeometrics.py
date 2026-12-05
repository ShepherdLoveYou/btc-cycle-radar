"""BGeometrics 解析（纯函数，无网络）。"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from openbb_bgeometrics.parse import long_rows, merge_series, missing_ids, series_points

FIXTURES = Path(__file__).parents[1] / "fixtures" / "bgeometrics"


def _load(name: str):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def test_mvrv_z_points() -> None:
    points = series_points(_load("mvrv_z"), "mvrvZscore")
    assert len(points) == 30
    assert list(points) == sorted(points)
    assert all(isinstance(day, date) for day in points)


def test_field_autodetect_when_preferred_missing() -> None:
    points = series_points(_load("sopr"), "unknownField")
    assert len(points) == 30


def test_null_values_are_skipped() -> None:
    payload = [
        {"d": "2026-12-01", "unixTs": 1, "sopr": None},
        {"d": "2026-12-02", "unixTs": 2, "sopr": 1.02},
    ]
    assert series_points(payload, "sopr") == {date(2026, 12, 2): 1.02}


def test_unix_timestamp_fallback() -> None:
    payload = [{"unixTs": 1796169600, "mvrv": 1.5}]
    points = series_points(payload, "mvrv")
    assert list(points) == [date(2026, 12, 2)]


def test_long_rows_have_series_id() -> None:
    rows = long_rows(_load("nupl"), "nupl", "nupl")
    assert len(rows) == 30
    assert rows[0]["series_id"] == "nupl"
    assert set(rows[0]) == {"series_id", "date", "value"}


def test_merge_series_builds_wide_rows() -> None:
    merged = merge_series(
        {"sopr": _load("sopr"), "mvrv": _load("mvrv")},
        {"sopr": "sopr", "mvrv": "mvrv"},
    )
    assert len(merged) == 30
    assert set(next(iter(merged.values()))) == {"sopr", "mvrv"}


def test_missing_ids() -> None:
    assert missing_ids(["a", "b", "c"], ["a", "c"]) == ["b"]


def test_non_list_payload_is_empty() -> None:
    assert series_points({"unexpected": True}, "x") == {}
