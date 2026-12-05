# BTC 周期雷达视觉重设计 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 BTC 周期雷达整站从"深蓝控制台"改为 Aspen 式近黑极简视觉，同时保留完整指标密度，并把图表从 Chart.js 换成 Lightweight Charts 5.3.0。

**Architecture:** 纯服务端渲染 + 原生 JS，无构建步骤。视觉层完全由 `static/css/styles.css` 的 CSS 变量驱动；模板只负责结构，数据仍由 `app.js` 通过既有 id 注入。图表层封装在 `charts.js`，对外仍导出 `renderSeries` / `renderOverviewChart` 两个函数，调用方无需感知库替换。

**Tech Stack:** FastAPI · Jinja2 · DuckDB · 原生 ES modules · Lightweight Charts 5.3.0 (Apache-2.0, UMD) · pytest · ruff

**Spec:** `docs/superpowers/specs/2026-12-04-btc-radar-redesign-design.md`

## Global Constraints

- 近黑底 `#0a0a0a`、纸白字 `#f2f2f2`、细线 `#232323`、次要字 `#a0a0a0`、脚注 `#6b6b6b`。
- 语义色：便宜 `#6fae8f`、中性 `#8a8a8a`、贵 `#c25b52`；阶段五色见 spec §5.1。
- 字体栈：`-apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Helvetica Neue", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC", "Segoe UI", Roboto, Arial, sans-serif`。
- Hero 标题 `clamp(40px, 5.6vw, 72px)` / 字重 300 / 字距 −0.03em / 行高 1.08。
- 全站无阴影；面板与卡片圆角 0；按钮与 chip 圆角 999px。
- 断点：1200 / 1024 / 768 / 640；卡片列数 5 / 4 / 3 / 2。
- 必须保留的 id：`stage-panel` `stage-name` `stage-score` `stage-coverage` `stage-window` `stage-confidence` `stage-hint` `low-confidence` `evidence` `votes-body` `overview-chart` `overview-chart-price` `overview-chart-empty` `cards` `empty-state` `data-time` `detail-value` `detail-percentile` `detail-vote` `detail-weight` `detail-source` `detail-window` `detail-updated` `detail-status` `series-chart` `chart-empty` `short-window` `sources-body` `config-weights` `config-count` `config-schema` `demo-readonly` `reload-config`。
- 必须保留的类名：`card` `card--{signal}` `card__head` `card__name` `card__short` `card__value` `card__meta` `card__signal` `card__foot` `card__missing`。
- `templates/base.html` 的 `<body>` 必须保留 `data-demo="{{ '1' if demo_mode else '0' }}"`。
- `static/js/app.js` 必须保留字面量 `reload.hidden = demo`。
- 图表全局名 `window.LightweightCharts`；v5 只有 `addSeries(LineSeries|AreaSeries, opts)`，无 `addLineSeries`。
- 不引入构建步骤、npm 运行时依赖、前端框架；不改后端 API/schema/指标算法。

## Review Focus

1. **静态站子路径部署**：`/<repo>/` 下任何 `/static/...`、`href="/"` 绝对路径都会 404——静态导出必须全部相对化。
2. **无数据首屏**：stage 为空时 hero 若整块隐藏，首屏只剩空白——必须保留标题并显示 "—"。
3. **移动端设置入口**：窄屏隐藏导航后 `/settings` 无入口，是功能回退。
4. **图表异常拖垮整页**：数据为空或 `window.LightweightCharts` 缺失时抛错会让后续卡片渲染中断。
5. **卡片渲染依赖类名**：`cardElement()` 生成的类名被改名会让 10 张卡样式全失效（但 DOM 仍在，不易察觉）。

---

### Task 1: 替换图表库并锁定 base 契约

**Files:**
- Create: `static/vendor/lightweight-charts.standalone.production.js`
- Delete: `static/vendor/chart.umd.min.js`
- Modify: `templates/base.html`
- Test: `tests/integration/test_pages_contract.py`

**Interfaces:**
- Produces: `window.LightweightCharts`（v5.3.0），供 Task 5 的 `charts.js` 使用。

- [ ] **Step 1: 写失败测试**

```python
# tests/integration/test_pages_contract.py
from fastapi.testclient import TestClient

from btc_radar.api.app import create_app


def _client():
    return TestClient(create_app(enable_ingest=False))


def test_base_loads_lightweight_charts_not_chartjs():
    html = _client().get("/").text
    assert "lightweight-charts.standalone.production.js" in html
    assert "chart.umd.min.js" not in html


def test_base_keeps_demo_marker_and_data_time():
    html = _client().get("/").text
    assert 'data-demo="' in html
    assert 'id="data-time"' in html
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run pytest tests/integration/test_pages_contract.py -q`
Expected: FAIL（仍引用 chart.umd.min.js）

- [ ] **Step 3: 下载并替换**

```bash
curl -sL https://unpkg.com/lightweight-charts@5.3.0/dist/lightweight-charts.standalone.production.js \
  -o static/vendor/lightweight-charts.standalone.production.js
rm static/vendor/chart.umd.min.js
```

`base.html` 中把 Chart.js 的 `<script>` 换成：

```html
<script src="/static/vendor/lightweight-charts.standalone.production.js" defer></script>
```

- [ ] **Step 4: 跑测试确认通过**

Run: `uv run pytest tests/integration/test_pages_contract.py -q`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add static/vendor templates/base.html tests/integration/test_pages_contract.py
git commit -m "feat(ui): swap Chart.js for Lightweight Charts 5.3.0"
```

---

### Task 2: 设计 token 与样式系统

**Files:**
- Modify: `static/css/styles.css`（全量重写）
- Test: `tests/integration/test_design_tokens.py`

**Interfaces:**
- Produces: CSS 变量 `--bg` `--surface` `--line` `--line-strong` `--text` `--text-dim` `--text-mute` `--cheap` `--fair` `--rich` `--stage-*` `--series-*`，供全部模板与 Task 5 的图表配色引用。

- [ ] **Step 1: 写失败测试**

```python
# tests/integration/test_design_tokens.py
from pathlib import Path

CSS = Path("static/css/styles.css").read_text(encoding="utf-8")

REQUIRED = {
    "--bg": "#0a0a0a",
    "--text": "#f2f2f2",
    "--line": "#232323",
    "--text-dim": "#a0a0a0",
    "--text-mute": "#6b6b6b",
    "--cheap": "#6fae8f",
    "--rich": "#c25b52",
}


def test_design_tokens_present_with_exact_values():
    for name, value in REQUIRED.items():
        assert f"{name}: {value}" in CSS.replace("  ", " "), f"missing {name}: {value}"


def test_no_box_shadow_left():
    assert "box-shadow" not in CSS
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run pytest tests/integration/test_design_tokens.py -q`
Expected: FAIL（旧变量是 `--bg: #0b1020`）

- [ ] **Step 3: 重写 `static/css/styles.css`**

按 spec §5 定义 token，按 §6 重写全部选择器。保留所有既有类名（`.card` 系列、`.stage-panel`、`.panel`、`.table`、`.chip`、`.btn`、`.toast` 等），只改视觉。阴影全部移除。

- [ ] **Step 4: 跑测试确认通过**

Run: `uv run pytest tests/integration/test_design_tokens.py -q`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add static/css/styles.css tests/integration/test_design_tokens.py
git commit -m "feat(ui): rebuild design system with near-black tokens"
```

---

### Task 3: 首页结构（hero + 图表区 + 卡片区）

**Files:**
- Modify: `templates/index.html`
- Test: `tests/integration/test_pages_contract.py`（追加）

**Interfaces:**
- Consumes: Task 2 的 token 与类名。
- Produces: hero 内的 `#stage-panel` 等既有 id；`#overview-chart` 由 `<canvas>` 改为 `<div>`（Task 5 依赖）。

- [ ] **Step 1: 追加失败测试**

```python
INDEX_IDS = [
    "stage-panel", "stage-name", "stage-score", "stage-coverage",
    "stage-window", "stage-confidence", "stage-hint", "low-confidence",
    "evidence", "votes-body", "overview-chart", "overview-chart-price",
    "overview-chart-empty", "cards", "empty-state",
]


def test_index_keeps_all_required_ids():
    html = _client().get("/").text
    for element_id in INDEX_IDS:
        assert f'id="{element_id}"' in html, f"lost id={element_id}"


def test_index_has_hero_copy():
    html = _client().get("/").text
    assert "hero" in html
    assert "index.hero.title" in html
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run pytest tests/integration/test_pages_contract.py -q`
Expected: FAIL（无 hero、无 `index.hero.title`）

- [ ] **Step 3: 重写 `templates/index.html`**

按 spec §6.1：hero（label / h1 / 巨型分数 / 阶段名 / 三列 meta / 静态下箭头）→ 价格区（标题 + range chips + 现价行 + `<div id="overview-chart">` + 空态）→ 卡片区（标题 + 排序 chips + `#cards`）→ 证据表（`<details id="evidence">`）。所有 id 原样保留，`data-i18n` 属性保留并新增 hero 的 4 个 key。

- [ ] **Step 4: 跑测试确认通过**

Run: `uv run pytest tests/integration/test_pages_contract.py -q`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add templates/index.html tests/integration/test_pages_contract.py
git commit -m "feat(ui): rebuild index with hero and full-width chart"
```

---

### Task 4: 详情页与设置页

**Files:**
- Modify: `templates/indicator.html`、`templates/settings.html`
- Test: `tests/integration/test_pages_contract.py`（追加）

**Interfaces:**
- Consumes: Task 2 的 token。
- Produces: `#series-chart` 改为 `<div>`（Task 5 依赖）；`data-demo` 标记不变。

- [ ] **Step 1: 追加失败测试**

```python
DETAIL_IDS = [
    "detail-value", "detail-percentile", "detail-vote", "detail-weight",
    "detail-source", "detail-window", "detail-updated", "detail-status",
    "series-chart", "chart-empty", "short-window",
]


def test_indicator_page_keeps_ids():
    html = _client().get("/indicator/ahr999").text
    for element_id in DETAIL_IDS:
        assert f'id="{element_id}"' in html, f"lost id={element_id}"


def test_settings_page_keeps_demo_marker_and_ids():
    html = _client().get("/settings").text
    assert 'data-demo="1"' in html or 'data-demo="0"' in html
    for element_id in ("sources-body", "config-weights", "config-count",
                       "config-schema", "demo-readonly", "reload-config"):
        assert f'id="{element_id}"' in html
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run pytest tests/integration/test_pages_contract.py -q`
Expected: FAIL（`series-chart` 仍是 canvas 但测试只查 id，故此项可能已过；至少 hero 测试未过）

- [ ] **Step 3: 重写两个模板**

详情页按 spec §6.2：返回链接、44px 标题、range chips、四数字横排、四元信息、`<div id="series-chart">`、说明区。设置页按 §6.3：四个区块用 `border-top` 分隔，表格无外框。

- [ ] **Step 4: 跑测试确认通过**

Run: `uv run pytest tests/integration/test_pages_contract.py -q`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add templates/indicator.html templates/settings.html tests/integration/test_pages_contract.py
git commit -m "feat(ui): restyle indicator and settings pages"
```

---

### Task 5: 图表封装（Lightweight Charts）

**Files:**
- Modify: `static/js/charts.js`（全量重写）
- Test: `tests/integration/test_chart_data_contract.py`

**Interfaces:**
- Consumes: `window.LightweightCharts`（Task 1）、`--series-*` 颜色（Task 2）。
- Produces:
  - `export function toChartData(points: Array<{d: string, v: number}>) -> Array<{time: string, value: number}>`
  - `export function renderSeries(el: HTMLElement, series: object, opts?: {lang?: string, actualLabel?: string}) -> object | null`
  - `export function renderOverviewChart(el: HTMLElement, payload: object, opts?: {labelMap?: object, live?: object}) -> object | null`

- [ ] **Step 1: 写失败测试（真实执行 JS 纯函数）**

```python
# tests/integration/test_chart_data_contract.py
import json
import subprocess
from pathlib import Path


def test_to_chart_data_filters_and_sorts():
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
        cwd=Path.cwd(), capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        {"time": "2026-12-02", "value": 53000.0},
        {"time": "2026-12-03", "value": 52000.0},
        {"time": "2026-12-05", "value": 44062.0},
    ]


def test_charts_js_no_longer_uses_chartjs():
    source = Path("static/js/charts.js").read_text(encoding="utf-8")
    assert "window.Chart" not in source
    assert "addSeries" in source
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run pytest tests/integration/test_chart_data_contract.py -q`
Expected: FAIL（`toChartData` 不存在）

- [ ] **Step 3: 重写 `static/js/charts.js`**

按 spec §7 实现：`toChartData` 过滤非有限值、去重、按日期升序；价格 `AreaSeries`（`#f2f2f2` + 渐变），基准线 `LineSeries`（1px），阈值与分位带用 `createPriceLine`，实时价用 `priceLine`，`subscribeCrosshairMove` 驱动自绘 tooltip，`ResizeObserver` 自适应，重绘前 `chart.remove()`。库缺失或数据为空时返回 `null` 且不抛错。

- [ ] **Step 4: 跑测试确认通过**

Run: `uv run pytest tests/integration/test_chart_data_contract.py -q`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add static/js/charts.js tests/integration/test_chart_data_contract.py
git commit -m "feat(chart): rewrite charts on Lightweight Charts"
```

---

### Task 6: 前端适配（hero 绑定、分位条、空态）

**Files:**
- Modify: `static/js/app.js`
- Test: `tests/integration/test_app_contract.py`

**Interfaces:**
- Consumes: Task 3/4 的模板 id、Task 5 的 `renderSeries` / `renderOverviewChart`。
- Produces: hero 数字与阶段绑定；卡片新增 `.card__bar > i` 分位条。

- [ ] **Step 1: 写失败测试**

```python
# tests/integration/test_app_contract.py
from pathlib import Path

JS = Path("static/js/app.js").read_text(encoding="utf-8")


def test_demo_reload_contract_preserved():
    assert "reload.hidden = demo" in JS


def test_card_builder_adds_percentile_bar():
    assert "card__bar" in JS


def test_stage_empty_does_not_hide_hero():
    # 空数据时只置 "—"，不得隐藏 stage-panel
    assert "stage-panel').hidden = true" not in JS
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run pytest tests/integration/test_app_contract.py -q`
Expected: FAIL（无 `card__bar`）

- [ ] **Step 3: 修改 `static/js/app.js`**

在 `cardElement()` 的 `value` 之后插入 `<span class="card__bar"><i style="width:{pct}%"></i></span>`（`pct` 取 `card.percentile*100`，非有限值时不插入）。`renderStage()` 的 stage 为空分支改为：不隐藏 `#stage-panel`，把 `#stage-name`/`#stage-score`/`#stage-confidence` 置 "—"，显示 `index.hero.no_data`，仅 `#empty-state` 与 `#cards` 走空态。图表取节点改为 `#overview-chart` / `#series-chart` 的 div。

- [ ] **Step 4: 跑测试确认通过**

Run: `uv run pytest tests/integration/test_app_contract.py -q`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add static/js/app.js tests/integration/test_app_contract.py
git commit -m "feat(ui): bind hero, add percentile bars, keep hero on empty"
```

---

### Task 7: Hero 文案（i18n）

**Files:**
- Modify: `src/btc_radar/i18n/zh.json`、`src/btc_radar/i18n/en.json`
- Test: `tests/unit/test_i18n.py`（既有测试覆盖 en ⊇ zh）

**Interfaces:**
- Produces: `index.hero.label` `index.hero.title` `index.hero.unit` `index.hero.note` `index.hero.no_data`。

- [ ] **Step 1: 跑既有测试确认当前通过**

Run: `uv run pytest tests/unit/test_i18n.py -q`
Expected: PASS（基线）

- [ ] **Step 2: 添加词条**

zh：

```json
"index.hero.label": "BTC · 链上周期",
"index.hero.title": "现在，周期的哪一段",
"index.hero.unit": "综合分数",
"index.hero.note": "分数越低，越接近周期底部",
"index.hero.no_data": "暂无数据，等待采集"
```

en：

```json
"index.hero.label": "BTC · ON-CHAIN CYCLE",
"index.hero.title": "Where are we in the cycle?",
"index.hero.unit": "Composite score",
"index.hero.note": "Lower means closer to a cycle bottom",
"index.hero.no_data": "No data yet"
```

- [ ] **Step 3: 跑测试确认通过**

Run: `uv run pytest tests/unit/test_i18n.py -q`
Expected: PASS（en 覆盖全部 zh key）

- [ ] **Step 4: 提交**

```bash
git add src/btc_radar/i18n/zh.json src/btc_radar/i18n/en.json
git commit -m "feat(i18n): add hero copy in zh and en"
```

---

### Task 8: 全量回归与静态导出验收

**Files:**
- Test: `tests/integration/test_static_export_contract.py`

**Interfaces:**
- Consumes: 前 7 个任务的全部产物。

- [ ] **Step 1: 写静态导出契约测试**

```python
# tests/integration/test_static_export_contract.py
import subprocess
from pathlib import Path

OUT = Path(".tmp-export-contract")


def test_static_export_is_relative_and_marked():
    result = subprocess.run(
        ["uv", "run", "python", "scripts/export_static.py", "--out", str(OUT)],
        capture_output=True, text=True, timeout=300,
    )
    assert result.returncode == 0, result.stderr
    index = (OUT / "index.html").read_text(encoding="utf-8")
    assert "BTC_RADAR_STATIC = true" in index
    assert 'href="/"' not in index
    assert 'src="/static/' not in index
```

- [ ] **Step 2: 跑测试确认通过（当前实现应已满足）**

Run: `uv run pytest tests/integration/test_static_export_contract.py -q`
Expected: PASS；若 FAIL 修 `scripts/export_static.py` 的改写规则

- [ ] **Step 3: 全量回归**

Run: `uv run ruff check src/ tests/ scripts/ && uv run pytest -q`
Expected: ruff `All checks passed`；pytest 全绿（129 + 新增）

- [ ] **Step 4: 视觉验收（1440×900 / 390×844）**

起本地服务，用 Playwright 截图首屏与指标区，逐条核对 spec §10 验收 1–5：首屏三要素、10 卡一屏、图表可交互、四页同源、中英切换与跳转正常。截图存 `.tmp-shots/` 供 QA 复核。

- [ ] **Step 5: 提交并清理**

```bash
rm -rf .tmp-export-contract .tmp-shots
git add tests/integration/test_static_export_contract.py
git commit -m "test: add static export and page contract tests"
```

---

## Self-Review

**Spec coverage：** §5 设计系统 → Task 2；§6.1 首页 → Task 3；§6.2/§6.3 → Task 4；§7 图表 → Task 5 + Task 1；§6.1 文案 → Task 7；§9 响应式 → Task 2 + Task 3；§10 验收 → Task 8；§3 约束（id/类名/workflow 断言）→ Task 1/3/4/6 的契约测试。

**Step scan：** 每个实现步骤只给签名、文件位置与 spec 固定值，未转录函数体；测试步骤给完整断言。

**Type consistency：** `toChartData` 在 Task 5 定义、Task 5 测试使用；`renderSeries`/`renderOverviewChart` 名称与现有 `app.js` 调用一致；`card__bar` 在 Task 6 定义并由 Task 2 的 CSS 承载样式。

**Review Focus：** 5 条分别由 Task 8（子路径）、Task 6（空数据 hero）、Task 3/4（移动端导航在模板中保留）、Task 5（库缺失返回 null）、Task 6 + Task 3（类名契约）覆盖。
