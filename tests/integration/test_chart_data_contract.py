"""图表数据契约测试：`toChartData` 用 node 真实执行，确保换库后数据规范化不变。

对应计划 Task 5。用 node 直跑 ES module 是为了在无浏览器环境下验证纯函数；
其余断言先剥掉注释再匹配，避免「注释里写了 addSeries 就算通过」的假阳性。
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

CHARTS_JS = Path("static/js/charts.js")


def _strip_js_comments(source: str) -> str:
    without_block = re.sub(r"/\*.*?\*/", " ", source, flags=re.S)
    return re.sub(r"(?<!:)//[^\n]*", " ", without_block)


CODE = re.sub(r"\s+", " ", _strip_js_comments(CHARTS_JS.read_text(encoding="utf-8")))


def test_to_chart_data_filters_and_sorts() -> None:
    script = """
import('./static/js/charts.js').then((m) => {
  const out = m.toChartData([
    { d: '2026-12-05', v: 44062 },
    { d: '2026-12-03', v: 52000 },
    { d: '2026-12-04', v: null },
    { d: '2026-12-02', v: 53000 },
  ]);
  process.stdout.write(JSON.stringify(out));
});
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=Path.cwd(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        {"time": "2026-12-02", "value": 53000.0},
        {"time": "2026-12-03", "value": 52000.0},
        {"time": "2026-12-05", "value": 44062.0},
    ]


def test_to_chart_data_dedupes_repeated_dates() -> None:
    script = """
import('./static/js/charts.js').then((m) => {
  const out = m.toChartData([
    { d: '2026-12-05', v: 1 },
    { d: '2026-12-05', v: 2 },
    { d: '2026-12-04', v: 3 },
  ]);
  process.stdout.write(JSON.stringify(out));
});
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=Path.cwd(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert len(json.loads(result.stdout)) == 2


def test_charts_js_no_longer_uses_chartjs() -> None:
    assert "window.Chart" not in CODE
    assert not re.search(r"\bnew Chart\(", CODE)
    assert "addSeries(" in CODE


def test_charts_js_keeps_public_api() -> None:
    assert "export function renderSeries" in CODE
    assert "export function renderOverviewChart" in CODE
    assert "export function destroyChart" in CODE


def test_charts_js_implements_interactions() -> None:
    # 验收 3 的交互实现点：十字光标、阈值线、自适应、销毁
    assert "subscribeCrosshairMove(" in CODE
    assert "createPriceLine(" in CODE
    assert "ResizeObserver" in CODE
    assert re.search(r"\.remove\(\)", CODE)


def test_charts_js_degrades_without_library() -> None:
    # 库缺失或数据为空时显示空态并返回 null，不抛错（Review Focus 4）
    assert "function lib()" in CODE
    assert "typeof window !== 'undefined'" in CODE
    assert len(re.findall(r"if \(!L \|\|", CODE)) == 2, "两个渲染入口都要有缺库守卫"
    assert "setEmptyState(options.emptyEl, true)" in CODE
    assert "return null" in CODE
