"""权重配置加载与校验（P0-09）。

硬约束：
- 缺任何必填键 → `ConfigInvalid`，消息包含完整 YAML 路径（如 `indicators.mvrv_z.weight`）；
- 权重和必须为 1.0（±1e-6）；
- `absolute_bands` 必须无重叠、无空洞、覆盖全实数轴；
- `stage.boundaries` 必须严格递增且落在 (-2, 2)；
- `indicators` 的键集合必须等于注册表卡片指标集合（多/少都报错）。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from btc_radar.domain.errors import ConfigInvalid

SCHEMA_VERSION = 1
WEIGHT_TOLERANCE = 1e-6


class Band(BaseModel):
    """绝对阈值区间（左闭右开）。"""

    model_config = ConfigDict(extra="forbid")

    vote: int = Field(ge=-2, le=2)
    gte: float | None = None
    lt: float | None = None


class IndicatorWeight(BaseModel):
    """单个指标的权重与投票配置。"""

    model_config = ConfigDict(extra="forbid")

    weight: float = Field(gt=0, le=1)
    vote_basis: Literal["absolute", "percentile"]
    absolute_bands: list[Band] | None = None

    @model_validator(mode="after")
    def _check_bands(self) -> IndicatorWeight:
        if self.vote_basis == "absolute" and not self.absolute_bands:
            raise ValueError("vote_basis=absolute 时必须提供 absolute_bands")
        if self.absolute_bands:
            _validate_bands(self.absolute_bands)
        return self


class PercentileSettings(BaseModel):
    """分位窗口设置。"""

    model_config = ConfigDict(extra="forbid")

    window: Literal["expanding"] = "expanding"
    min_days: int = Field(default=365, ge=1)
    low_confidence_days: int = Field(default=730, ge=1)


class StageBoundaries(BaseModel):
    """阶段分界（严格递增，落在 (-2, 2)）。"""

    model_config = ConfigDict(extra="forbid")

    capitulation_max: float
    accumulation_max: float
    markup_max: float
    distribution_max: float

    @model_validator(mode="after")
    def _check_order(self) -> StageBoundaries:
        values = [
            self.capitulation_max,
            self.accumulation_max,
            self.markup_max,
            self.distribution_max,
        ]
        for prev, cur in zip(values, values[1:], strict=False):
            if not prev < cur:
                raise ValueError(
                    "stage.boundaries 必须严格递增: "
                    f"{values}（{prev} 不小于 {cur}）"
                )
        for name, value in zip(
            ("capitulation_max", "accumulation_max", "markup_max", "distribution_max"),
            values,
            strict=True,
        ):
            if not -2.0 < value < 2.0:
                raise ValueError(f"stage.boundaries.{name}={value} 必须落在 (-2, 2)")
        return self


class StageSettings(BaseModel):
    """阶段聚合与置信度设置。"""

    model_config = ConfigDict(extra="forbid")

    boundaries: StageBoundaries
    min_coverage: float = Field(default=0.60, gt=0, le=1)
    medium_coverage: float = Field(default=0.80, gt=0, le=1)
    medium_window_days: int = Field(default=1095, ge=1)

    @model_validator(mode="after")
    def _check_coverage(self) -> StageSettings:
        if self.medium_coverage < self.min_coverage:
            raise ValueError("stage.medium_coverage 必须 >= stage.min_coverage")
        return self


class WeightsConfig(BaseModel):
    """`config/weights.yaml` 的完整映射。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: int
    percentile: PercentileSettings
    stage: StageSettings
    percentile_bands: dict[str, int]
    indicators: dict[str, IndicatorWeight]

    @model_validator(mode="after")
    def _check_global(self) -> WeightsConfig:
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(
                f"schema_version 必须为 {SCHEMA_VERSION}，收到 {self.schema_version}"
            )
        total = sum(item.weight for item in self.indicators.values())
        if abs(total - 1.0) > WEIGHT_TOLERANCE:
            raise ValueError(
                f"indicators 权重之和必须为 1.0（±{WEIGHT_TOLERANCE}），实际为 {total:.6f}"
            )
        expected_keys = {"p10", "p30", "p70", "p90"}
        if set(self.percentile_bands) != expected_keys:
            raise ValueError(
                f"percentile_bands 必须且只能包含 {sorted(expected_keys)}，"
                f"收到 {sorted(self.percentile_bands)}"
            )
        ordered = [self.percentile_bands[k] for k in ("p10", "p30", "p70", "p90")]
        for prev, cur in zip(ordered, ordered[1:], strict=False):
            if not prev < cur:
                raise ValueError(f"percentile_bands 的 vote 必须严格递增，收到 {ordered}")
        return self


def _validate_bands(bands: Sequence[Band]) -> None:
    """校验绝对阈值区间：无重叠、无空洞、覆盖全实数轴。"""
    ordered = sorted(bands, key=lambda b: float("-inf") if b.gte is None else b.gte)
    if ordered[0].gte is not None:
        raise ValueError("absolute_bands 必须从 -∞ 开始（第一条只能有 lt）")
    if ordered[-1].lt is not None:
        raise ValueError("absolute_bands 必须延伸到 +∞（最后一条只能有 gte）")
    for band in ordered:
        if band.gte is None and band.lt is None:
            raise ValueError("absolute_bands 每条至少需要一个边界")
        if band.gte is not None and band.lt is not None and band.gte >= band.lt:
            raise ValueError(f"absolute_bands 区间非法: gte={band.gte} 不小于 lt={band.lt}")
    for prev, cur in zip(ordered, ordered[1:], strict=False):
        if prev.lt is None:
            raise ValueError("absolute_bands 存在无上界的中间区间")
        if cur.gte is None or abs(prev.lt - cur.gte) > 1e-9:
            raise ValueError(
                f"absolute_bands 存在重叠或空洞: {prev.lt} -> {cur.gte}"
            )


def _format_validation_error(exc: ValidationError) -> list[str]:
    messages: list[str] = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ())) or "<root>"
        message = error.get("msg", "invalid value")
        messages.append(f"{location}: {message}")
    return messages


def load_weights(path: str | Path, expected_ids: Sequence[str] | None = None) -> WeightsConfig:
    """加载并校验权重配置。

    Args:
        path: `weights.yaml` 路径。
        expected_ids: 注册表卡片指标 ID 集合；给定时校验键集合完全一致。

    Raises:
        ConfigInvalid: 文件缺失 / 解析失败 / 校验失败（消息含完整 YAML 路径）。
    """
    weights_path = Path(path)
    if not weights_path.exists():
        raise ConfigInvalid([f"weights 文件不存在: {weights_path}"])
    try:
        raw = yaml.safe_load(weights_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigInvalid([f"{weights_path}: YAML 解析失败: {type(exc).__name__}"]) from None
    if not isinstance(raw, dict):
        raise ConfigInvalid([f"{weights_path}: 顶层必须是映射"])

    try:
        config = WeightsConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigInvalid(_format_validation_error(exc)) from None

    if expected_ids is not None:
        expected = set(expected_ids)
        actual = set(config.indicators)
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        errors: list[str] = []
        if missing:
            errors.append(f"indicators: 缺少指标配置 {missing}")
        if extra:
            errors.append(f"indicators: 存在未注册的指标配置 {extra}")
        if errors:
            raise ConfigInvalid(errors)
    return config


def load_indicator_params(path: str | Path) -> dict[str, dict[str, object]]:
    """加载派生指标参数（`config/indicators.yaml`）。

    Returns:
        以指标 ID 为键的参数映射；`ahr999.anchor_date` 转为 `date`。
    """
    params_path = Path(path)
    if not params_path.exists():
        raise ConfigInvalid([f"indicators 参数文件不存在: {params_path}"])
    try:
        raw = yaml.safe_load(params_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigInvalid([f"{params_path}: YAML 解析失败: {type(exc).__name__}"]) from None
    if not isinstance(raw, dict):
        raise ConfigInvalid([f"{params_path}: 顶层必须是映射"])
    params: dict[str, dict[str, object]] = {}
    for key, value in raw.items():
        if key == "schema_version":
            continue
        if not isinstance(value, Mapping):
            raise ConfigInvalid([f"{params_path}: {key} 必须是映射"])
        params[str(key)] = dict(value)
    ahr999 = params.get("ahr999")
    if ahr999 is not None:
        anchor = ahr999.get("anchor_date")
        if isinstance(anchor, str):
            try:
                ahr999["anchor_date"] = date.fromisoformat(anchor)
            except ValueError as exc:
                raise ConfigInvalid(
                    [f"{params_path}: ahr999.anchor_date 不是合法日期: {anchor}"]
                ) from exc
    return params
