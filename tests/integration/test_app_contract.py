"""前端行为契约测试：app.js 必须保留 demo 只读断言、分位条与「空数据不隐藏 hero」。

对应计划 Task 6。app.js 依赖浏览器 DOM，无法在 pytest 里执行，因此这里做**源码级**断言；
为防「注释里写一句就通过」的假阳性，所有断言都先剥掉 JS 注释再匹配，并尽量落到函数体内部。
"""

from __future__ import annotations

import re
from pathlib import Path

JS = Path("static/js/app.js").read_text(encoding="utf-8")


def _strip_js_comments(source: str) -> str:
    """去掉块注释与行注释，避免注释内容满足断言。"""
    without_block = re.sub(r"/\*.*?\*/", " ", source, flags=re.S)
    return re.sub(r"(?<!:)//[^\n]*", " ", without_block)


def _normalize(source: str) -> str:
    return re.sub(r"\s+", " ", _strip_js_comments(source))


def _function_body(code: str, name: str) -> str:
    """按大括号配对截出 `function <name>(...) {...}` 的函数体。"""
    start = code.index(f"function {name}(")
    open_index = code.index("{", start)
    depth = 0
    for index in range(open_index, len(code)):
        if code[index] == "{":
            depth += 1
        elif code[index] == "}":
            depth -= 1
            if depth == 0:
                return code[open_index : index + 1]
    raise AssertionError(f"unterminated function: {name}")


CODE = _normalize(JS)


def test_demo_reload_contract_preserved() -> None:
    # .github/workflows/demo.yml 依赖这一行字面量
    assert "reload.hidden = demo" in CODE


def test_card_builder_adds_percentile_bar() -> None:
    body = _function_body(CODE, "cardElement")
    assert "bar.className = 'card__bar'" in body
    assert "card__bar-fill" in body
    # 分位条必须真的挂到卡片上，否则样式再好也不会渲染
    assert re.search(r"link\.append\([^)]*\bbar\b", body), "card__bar 未插入卡片 DOM"


def test_stage_empty_does_not_hide_hero() -> None:
    # 空数据时只置 "—"，不得隐藏 stage-panel（设计 §12-4）
    assert re.search(r"stage-panel[^;]{0,40}?hidden\s*=\s*true", CODE) is None
    body = _function_body(CODE, "renderHeroNoData")
    assert "panel.hidden = true" not in body, "空数据态不得隐藏 hero 面板"
    assert "panel.hidden = false" in body, "空数据态应显式显示 hero 面板"
    assert body.count("'—'") >= 3, "空数据态应把阶段/分数/覆盖率等置为破折号"
    assert "hero-no-data" in body, "空数据态应显示 index.hero.no_data 提示"


def test_chart_hosts_are_divs_not_canvases() -> None:
    assert "getContext(" not in CODE
    assert "destroyChart" in CODE
    assert "renderOverviewChart(host," in CODE
    assert "renderSeries(host," in CODE


def test_no_data_branch_keeps_cards_empty_state() -> None:
    # 卡片区仍走空态：#empty-state 显示、#cards 隐藏
    body = _function_body(CODE, "renderStage")
    assert "cards.hidden = true" in body
    assert "empty.hidden = false" in body
