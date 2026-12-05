"""设计系统契约测试：token 值必须与设计文档 §5 完全一致，且不得残留阴影 / 旧配色。

对应计划 Task 2。token 是整站视觉的唯一来源，改值等于改设计，故用精确断言锁死。
"""

from __future__ import annotations

from pathlib import Path

CSS = Path("static/css/styles.css").read_text(encoding="utf-8")
NORMALIZED = CSS.replace("  ", " ")

REQUIRED = {
    "--bg": "#0a0a0a",
    "--surface": "#101010",
    "--line": "#232323",
    "--line-strong": "#333333",
    "--text": "#f2f2f2",
    "--text-dim": "#a0a0a0",
    "--text-mute": "#6b6b6b",
    "--cheap": "#6fae8f",
    "--fair": "#8a8a8a",
    "--rich": "#c25b52",
    "--stage-capitulation": "#6fae8f",
    "--stage-accumulation": "#9ec4a8",
    "--stage-markup": "#8fa6c4",
    "--stage-distribution": "#c9a961",
    "--stage-euphoria": "#c25b52",
    "--series-price": "#f2f2f2",
    "--series-sth": "#c98a5f",
    "--series-lth": "#6fae8f",
    "--series-realized": "#c9a961",
    "--series-ma200w": "#6b6b6b",
    "--series-live": "#c25b52",
}

CARD_CLASSES = (
    ".card",
    ".card--undervalued",
    ".card--neutral",
    ".card--overvalued",
    ".card--unknown",
    ".card__head",
    ".card__name",
    ".card__short",
    ".card__value",
    ".card__meta",
    ".card__signal",
    ".card__foot",
    ".card__missing",
    ".card__bar",
)


def test_design_tokens_present_with_exact_values() -> None:
    for name, value in REQUIRED.items():
        assert f"{name}: {value}" in NORMALIZED, f"missing {name}: {value}"


def test_no_box_shadow_left() -> None:
    assert "box-shadow" not in CSS


def test_card_classes_preserved() -> None:
    for class_name in CARD_CLASSES:
        assert class_name in CSS, f"missing {class_name}"


def test_no_legacy_blue_console_palette() -> None:
    """旧「深蓝控制台」配色不得残留。"""
    for legacy in ("#0b1020", "#4c7dff", "#5b8cff", "#6366f1", "#8b5cf6"):
        assert legacy not in CSS.lower(), f"legacy color left: {legacy}"


def test_hero_typography_matches_spec() -> None:
    assert "clamp(40px, 5.6vw, 72px)" in NORMALIZED
    assert "font-weight: 300" in NORMALIZED
    assert "letter-spacing: -0.03em" in NORMALIZED
    assert "line-height: 1.08" in NORMALIZED


def test_rounded_only_for_pills_and_inputs() -> None:
    """卡片与面板圆角 0，只有 chip/按钮用胶囊（设计 §5.3）。"""
    assert ".card {" in CSS
    card_block = CSS.split(".card {", 1)[1].split("}", 1)[0]
    assert "border-radius: 0" in card_block
    assert "border-radius: 999px" in CSS


def test_responsive_breakpoints_defined() -> None:
    for width in ("1199px", "1023px", "767px", "639px"):
        assert f"max-width: {width}" in CSS, f"missing breakpoint {width}"


def test_focus_visible_uses_paper_outline() -> None:
    assert ":focus-visible" in CSS
    focus_block = CSS.split(":focus-visible", 1)[1].split("}", 1)[0]
    assert "outline" in focus_block
    assert "--paper" in focus_block


def test_reduced_motion_is_respected() -> None:
    assert "prefers-reduced-motion: reduce" in CSS
