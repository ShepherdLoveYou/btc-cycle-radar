"""i18n 词典完整性与回退规则（P0-05）。"""

from __future__ import annotations

import json

from btc_radar.i18n import (
    available_langs,
    extra_keys,
    load_dict,
    missing_keys,
    negotiate_lang,
    translate,
)


def test_en_covers_all_zh_keys() -> None:
    assert missing_keys("en") == []
    assert extra_keys("en") == []


def test_dictionary_is_flat() -> None:
    for lang in available_langs():
        data = load_dict(lang)
        assert data
        for key, value in data.items():
            assert "." in key
            assert isinstance(value, str)


def test_unknown_key_returns_empty_not_key() -> None:
    assert translate("en", "does.not.exist") == ""


def test_en_falls_back_to_zh(tmp_path, monkeypatch) -> None:
    from btc_radar import i18n

    monkeypatch.setattr(i18n, "load_dict", lambda lang: {"k": "中文"} if lang == "zh" else {})
    assert i18n.translate("en", "k") == "中文"


def test_negotiate_language() -> None:
    assert negotiate_lang("en-US,en;q=0.9") == "en"
    assert negotiate_lang("zh-CN,zh;q=0.9") == "zh"
    assert negotiate_lang("fr-FR") == "zh"
    assert negotiate_lang(None) == "zh"


def test_indicator_keys_exist_for_all_registered() -> None:
    from btc_radar.domain import registry

    registry.discover()
    zh = load_dict("zh")
    for spec in registry.all_specs():
        for field in ("name", "short", "desc", "formula", "unit"):
            assert f"indicator.{spec.id}.{field}" in zh


def test_stage_and_signal_keys_exist() -> None:
    zh = load_dict("zh")
    for stage in ("capitulation", "accumulation", "markup", "distribution", "euphoria"):
        assert f"stage.{stage}.name" in zh
        assert f"stage.{stage}.hint" in zh
    for signal in ("undervalued", "neutral", "overvalued", "unknown"):
        assert f"signal.{signal}" in zh
    for reason in ("not_configured", "insufficient_data", "fetch_failed", "low_coverage", "short_window"):
        assert f"reason.{reason}" in zh


def test_json_files_are_valid() -> None:
    from btc_radar.i18n import I18N_DIR

    for lang in available_langs():
        json.loads((I18N_DIR / f"{lang}.json").read_text(encoding="utf-8"))


HERO_KEYS = (
    "index.hero.label",
    "index.hero.title",
    "index.hero.unit",
    "index.hero.note",
    "index.hero.no_data",
)


def test_hero_keys_exist_in_both_langs() -> None:
    """hero 文案是首屏唯一的信息入口，双语都必须有非空译文。

    `test_en_covers_all_zh_keys` 只保证 zh/en 键集一致，两边同时丢失同一个 key 时
    它不会失败；这里按 key 名逐个锁死，防止「双语一起丢」的静默回归。
    """
    for lang in ("zh", "en"):
        data = load_dict(lang)
        for key in HERO_KEYS:
            assert key in data, f"{lang} 缺少 {key}"
            assert data[key].strip(), f"{lang} 的 {key} 为空"

