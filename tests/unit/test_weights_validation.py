"""权重配置加载与校验（P0-09）。"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from btc_radar.config import PROJECT_ROOT
from btc_radar.domain.errors import ConfigInvalid
from btc_radar.domain.weights import load_indicator_params, load_weights

FIXTURES = Path(__file__).parents[1] / "fixtures" / "weights"


def test_valid_config_loads() -> None:
    config = load_weights(FIXTURES / "valid.yaml")
    assert config.schema_version == 1
    assert sum(item.weight for item in config.indicators.values()) == pytest.approx(1.0)
    assert set(config.indicators) == {
        "mvrv_z",
        "puell",
        "sopr",
        "ahr999",
        "mayer",
        "nupl",
        "mvrv_ratio",
        "realized_price",
        "sth_lth_rp",
        "ma200w",
    }


def test_missing_key_reports_full_path() -> None:
    with pytest.raises(ConfigInvalid) as excinfo:
        load_weights(FIXTURES / "missing_key.yaml")
    message = str(excinfo.value)
    assert "indicators.mvrv_z.weight" in message


def test_overlapping_bands_rejected() -> None:
    with pytest.raises(ConfigInvalid) as excinfo:
        load_weights(FIXTURES / "bad_band.yaml")
    assert "absolute_bands" in str(excinfo.value)


def test_weight_sum_must_be_one(tmp_path: Path) -> None:
    raw = yaml.safe_load((FIXTURES / "valid.yaml").read_text(encoding="utf-8"))
    raw["indicators"]["mvrv_z"]["weight"] = 0.20
    path = tmp_path / "bad_sum.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ConfigInvalid) as excinfo:
        load_weights(path)
    assert "权重之和" in str(excinfo.value)


def test_expected_ids_must_match() -> None:
    with pytest.raises(ConfigInvalid) as excinfo:
        load_weights(FIXTURES / "valid.yaml", ["mvrv_z", "not_registered"])
    assert "缺少指标配置" in str(excinfo.value)

    with pytest.raises(ConfigInvalid) as excinfo:
        load_weights(FIXTURES / "valid.yaml", ["mvrv_z"])
    assert "未注册的指标配置" in str(excinfo.value)


def test_missing_file_raises() -> None:
    with pytest.raises(ConfigInvalid):
        load_weights(FIXTURES / "does_not_exist.yaml")


def test_boundaries_must_be_increasing(tmp_path: Path) -> None:
    raw = yaml.safe_load((FIXTURES / "valid.yaml").read_text(encoding="utf-8"))
    raw["stage"]["boundaries"]["accumulation_max"] = -2.0
    path = tmp_path / "bad_boundaries.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ConfigInvalid) as excinfo:
        load_weights(path)
    assert "boundaries" in str(excinfo.value)


def test_indicator_params_parse_anchor_date() -> None:
    params = load_indicator_params(PROJECT_ROOT / "config" / "indicators.yaml")
    assert params["ahr999"]["anchor_date"].isoformat() == "2009-01-03"
    assert params["ma200w"]["ma_window"] == 1400
