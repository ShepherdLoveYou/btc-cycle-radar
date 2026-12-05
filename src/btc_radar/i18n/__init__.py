"""i18n：词典加载、语言协商与翻译函数。

规则（架构 §7.4）：
- `zh.json` 是真源；`en.json` 缺键 → 回退中文 → 再缺 → 返回空串（**绝不显示 key 原文**）。
- 全部 key 扁平化，避免嵌套取值路径。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

I18N_DIR = Path(__file__).resolve().parent
SUPPORTED_LANGS: tuple[str, ...] = ("zh", "en")
FALLBACK_LANG = "zh"


@lru_cache(maxsize=8)
def load_dict(lang: str) -> dict[str, str]:
    """加载词典（缺失文件返回空字典）。"""
    path = I18N_DIR / f"{lang}.json"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    return {str(key): str(value) for key, value in data.items()}


def available_langs() -> tuple[str, ...]:
    return SUPPORTED_LANGS


def negotiate_lang(accept_language: str | None, default: str = FALLBACK_LANG) -> str:
    """按 `Accept-Language` 协商语言；无法判断时返回默认中文。"""
    if not accept_language:
        return default
    for chunk in accept_language.split(","):
        tag = chunk.split(";")[0].strip().lower()
        if tag.startswith("zh"):
            return "zh"
        if tag.startswith("en"):
            return "en"
    return default


def translate(lang: str, key: str, **params: object) -> str:
    """取译文：当前语言 → 中文 → 空串（绝不回显 key）。"""
    primary = load_dict(lang).get(key)
    if primary is None:
        primary = load_dict(FALLBACK_LANG).get(key, "")
    if params:
        try:
            return primary.format(**params)
        except (KeyError, IndexError, ValueError):
            return primary
    return primary


def translator(lang: str) -> Callable[..., str]:
    """返回绑定语言的翻译函数（供 Jinja2 模板使用）。"""

    def _t(key: str, **params: object) -> str:
        return translate(lang, key, **params)

    return _t


def missing_keys(lang: str) -> list[str]:
    """当前语言相对中文真源缺失的 key（CI 校验用）。"""
    base = set(load_dict(FALLBACK_LANG))
    other = set(load_dict(lang))
    return sorted(base - other)


def extra_keys(lang: str) -> list[str]:
    """当前语言多出的 key（应为空）。"""
    base = set(load_dict(FALLBACK_LANG))
    other = set(load_dict(lang))
    return sorted(other - base)
