# BTC 周期雷达 · 视觉重设计（Aspen 风格）

- 日期：2026-12-04
- 状态：待批准
- 参考：https://www.aspenlab.io/cn （仅取视觉语言，不取作品集的信息结构）
- 范围：`templates/*.html`、`static/css/styles.css`、`static/js/charts.js`、`static/js/app.js`（少量）、`static/vendor/`

## 1. 意图与原因

雷达已经能算、能看、能发布到 GitHub Pages，但视觉是"深蓝控制台"：14px 正文、带边框带阴影的卡片、5 列密集网格、蓝紫强调色。它像内部工具，不像一个值得别人 star 的开源项目。

目标是把整站视觉语言换成 Aspen 那种气质——近黑底、超大细体标题、大留白、去边框、细线分隔——但**不牺牲数据密度**：作品感在上，数据往下沉但完整可见。

## 2. 目标 / 非目标 / 反目标

**目标**
- 首屏先给"一句话 + 一个巨大数字"，让人 3 秒知道现在处于周期哪一段。
- 完整指标面板仍在首页，往下滚即可看到，不折叠、不跳转。
- 价格主图升级为专业金融图表（真时间轴、十字光标、缩放、4 条成本基准线）。
- 详情页与设置页共用同一套设计 token，整站一致。
- 保持零构建、纯静态可部署（GitHub Pages）。

**非目标**
- 不改数据层、指标算法、阶段判定、API 契约。
- 不引入前端框架、不引入 bundler/构建步骤。
- 不改 i18n 机制，只新增词条。
- 不做多页叙事拆分（landing / dashboard / method 分家）。

**反目标（做了就算失败）**
- 为了"高级感"把数据藏进折叠、tab 或二级页。
- 引入滚动动画、视差、鼠标跟随等装饰性动效，拖慢首屏。
- 全黑白导致红绿语义丢失，用户看不出便宜/贵。
- 静态导出（GitHub Pages 子路径）下链接或资源 404。

## 3. 约束

- 模板是 Jinja2，页面由 FastAPI 渲染；`scripts/export_static.py` 会把 `/static/`、`href="/"`、`href="/settings"` 改写成相对路径。新增链接不能是绝对路径。
- `app.js` 大量依赖固定 id（`stage-panel`、`stage-name`、`stage-score`、`cards`、`votes-body`、`overview-chart`、`overview-chart-price`、`overview-chart-empty`、`series-chart`、`chart-empty`、`sources-body`、`config-*`、`reload-config` 等）。**所有 id 必须原样保留。**
- 卡片由 `app.js` 的 `cardElement()` 动态创建，类名为 `card card--{signal}`、`card__head`、`card__name`、`card__short`、`card__value`、`card__meta`、`card__signal`、`card__foot`、`card__missing`。样式重写以这些类名为准，避免大改 JS。
- 现有测试 129 项，包含页面路由与 API 快照断言；已确认 `tests/` **没有**依赖具体 CSS 类名或中文文案，模板重构不会触发测试回归。
- `.github/workflows/demo.yml` 有两条契约断言必须保留：设置页 HTML 里 `data-demo="1"` 标记；`static/js/app.js` 里字面量 `reload.hidden = demo`。
- 静态导出后 `live-price.json` 为 `data:null`，图表必须优雅降级（不画实时线）。
- 中文字体在 Windows 下没有 300 字重（微软雅黑最细 400），细体标题在部分环境会回退到 400，设计需接受这个降级。

## 4. 方案（已选 B）

| 方案 | 内容 | 取舍 |
|---|---|---|
| A 只换皮 | 仅重写 CSS | 低风险，但拿不到 Aspen 的"结构感"，仍是仪表盘 |
| **B 重排 + 重建设计系统** | 模板重构 + token + 图表升级 | 改动 5 个文件，需完整回归；能同时拿到气质与数据密度 |
| C 作品集化拆分 | 多页叙事 | 导航复杂、数据要多点一次，与"完整面板可见"冲突 |

选 B。图表库选 `lightweight-charts@5.3.0`（Apache-2.0，standalone 约 50KB gzip），替换 Chart.js。

## 5. 设计系统

### 5.1 颜色

```css
--bg:            #0a0a0a;   /* 页面底 */
--surface:       #101010;   /* 抬升面（卡片 hover、代码块） */
--line:          #232323;   /* 细分隔线 */
--line-strong:   #333333;   /* 强调分隔 */
--text:          #f2f2f2;   /* 主文字 */
--text-dim:      #a0a0a0;   /* 次要文字 */
--text-mute:     #6b6b6b;   /* 标签、脚注 */
--paper:         #f2f2f2;   /* 主按钮/反白块 */

/* 语义（估值，不是涨跌）：降饱和，避免霓虹 */
--cheap:         #6fae8f;   /* 便宜 / undervalued */
--fair:          #8a8a8a;   /* 中性 */
--rich:          #c25b52;   /* 贵 / overvalued */

/* 阶段 */
--stage-capitulation:  #6fae8f;
--stage-accumulation:  #9ec4a8;
--stage-markup:        #8fa6c4;
--stage-distribution:  #c9a961;
--stage-euphoria:      #c25b52;

/* 图表序列 */
--series-price:     #f2f2f2;
--series-sth:       #c98a5f;
--series-lth:       #6fae8f;
--series-realized:  #c9a961;
--series-ma200w:    #6b6b6b;
--series-live:      #c25b52;
```

说明：涨红跌绿是价格变动语汇，本项目的红绿表示"贵/便宜"（估值分位），沿用现有语义（绿=便宜）不变。图表价格主线用纸白而非彩色，让基准线承担颜色信息。

### 5.2 字体

```css
--font: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text",
        "Helvetica Neue", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC",
        "Segoe UI", Roboto, Arial, sans-serif;
```

| 角色 | 字号 | 字重 | 字距 | 行高 |
|---|---|---|---|---|
| Hero 标题 | `clamp(40px, 5.6vw, 72px)` | 300 | −0.03em | 1.08 |
| 页面 H1 | `clamp(32px, 3.6vw, 44px)` | 300 | −0.02em | 1.15 |
| 区块 H2 | 20px | 400 | −0.01em | 1.3 |
| 正文 | 15px | 400 | 0 | 1.65 |
| 小字 | 12px | 400 | 0.01em | 1.5 |
| 标签（全大写） | 11px | 500 | 0.12em | 1.4 |
| 数字 | 继承 | 300–500 | −0.01em | 1.1 |

所有数字加 `font-variant-numeric: tabular-nums`。

### 5.3 间距 / 线条 / 圆角

- 间距基数 8：8 / 16 / 24 / 32 / 48 / 64 / 96。
- 区块垂直间距：桌面 96px，移动 56px。
- 容器：`max-width: 1200px`，左右 padding 桌面 40px、移动 20px。
- 圆角：卡片与面板 **0**；按钮与 chip 999px（胶囊）；输入框 4px。
- 阴影：全部移除。层次只靠留白与 1px 线。
- 分割：`border-top: 1px solid var(--line)`。

## 6. 页面结构

### 6.1 首页

```
topbar (sticky, 64px, 背景 rgba(10,10,10,.8) + blur)
  品牌：₿ + BTC 周期雷达        总览 / 设置        demo 徽章 · 中/EN

hero (min-height 60vh, 内容底部对齐)
  标签：BTC · ON-CHAIN CYCLE
  h1：现在，周期的哪一段
  巨型数字：-1.33
  副行：深度底部 · 高置信度
  三列 meta：权重覆盖 100% / 数据窗口 3062 天 / 数据时间 2026-12-05
  向下箭头（无动画，静态）
  无数据态：h1 与标签常驻，数字/阶段/置信度显示 "—"，meta 显示"暂无数据"

section 价格周期
  标题 + 说明（一行 muted）
  range chips：1Y / 3Y / ALL（文字按钮，active 下划线）
  现价行（muted，右对齐）
  图表：全宽，高 460px（移动 320px），Lightweight Charts
  图例：自绘 HTML，色块 + 名称，可点击隐藏

section 指标
  标题 + 排序 chips（按类别 / 按信号）
  10 张卡，5 列 × 2 行（≥1200），4 列（1024–1199），3 列（768–1023），2 列（<768）
  卡片：名称 + 简称 / 大数值 / 分位细条 / 信号 / 日期 + 投票
  卡片无边框，靠网格线（gap + border-top）分隔

section 判断依据
  <details> 折叠，表格单色，行线 1px

footer：免责 · 许可 · 版本（12px mute，单行）
```

**Hero 文案**（新增 i18n key，zh/en 各一份；英文为提议稿，可在批准时改）

| key | zh | en |
|---|---|---|
| `index.hero.label` | BTC · 链上周期 | BTC · ON-CHAIN CYCLE |
| `index.hero.title` | 现在，周期的哪一段 | Where are we in the cycle? |
| `index.hero.unit` | 综合分数 | Composite score |
| `index.hero.note` | 分数越低，越接近周期底部 | Lower means closer to a cycle bottom |
| `index.hero.no_data` | 暂无数据，等待采集 | No data yet |

### 6.2 详情页

- 返回链接（← 返回总览），12px mute。
- 标题 44px/300 + 一句简介（15px dim）。
- range chips 右上。
- 四个关键数字横排（当前值 / 分位 / 投票 / 权重），28px/300，标签 11px 大写。
- 第二排：来源 / 窗口 / 更新 / 状态，同样式，dim。
- 图表 420px。
- 说明区：标题 + 正文 + 公式（等宽字体 12px，`--surface` 底，padding 12）。

### 6.3 设置页

- H1 44px/300。
- 四个区块，每块 `border-top: 1px solid var(--line)`，标题 20px/400。
- 表格：无外框，行线 1px，表头 11px 大写 mute。
- 按钮：胶囊描边（1px `--line-strong`），hover 反白。

## 7. 图表层（Lightweight Charts 5.3.0）

- Vendor：`static/vendor/lightweight-charts.standalone.production.js`，`base.html` 用普通 `<script defer>` 引入（UMD，全局 `LightweightCharts`）。移除 Chart.js 的 script 标签与 `static/vendor/chart.umd.min.js`。
- 创建：

```js
const chart = LightweightCharts.createChart(el, {
  layout: { background: { type: 'solid', color: 'transparent' }, textColor: '#a0a0a0', fontFamily: FONT, fontSize: 11, attributionLogo: false },
  grid: { vertLines: { color: '#1a1a1a' }, horzLines: { color: '#1a1a1a' } },
  rightPriceScale: { borderColor: '#232323', scaleMargins: { top: 0.12, bottom: 0.08 } },
  timeScale: { borderColor: '#232323', fixLeftEdge: true, rightOffset: 2 },
  crosshair: { mode: LightweightCharts.CrosshairMode.Magnet },
  handleScroll: true, handleScale: true,
  localization: { locale: lang === 'zh' ? 'zh-CN' : 'en-US' },
});
```

- 数据：`{ time: 'YYYY-MM-DD', value: number }`，按时间升序、去重、过滤非有限值。
- 价格主线：`AreaSeries`，`lineColor: #f2f2f2`、`topColor: rgba(242,242,242,.18)`、`bottomColor: rgba(242,242,242,0)`、`lineWidth: 2`。
- 基准线（STH-RP / LTH-RP / Realized / 200W MA）：`LineSeries`，`lineWidth: 1`，颜色见 token，无面积。
- 阈值：`priceSeries.createPriceLine({ price, color, lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dashed, axisLabelVisible: true, title: '+2' })`。阈值来自 `series.thresholds.bands[].gte`。
- 分位带：`percentile_band` 的 p10/p90 各画一条 `LineStyle.Dotted` 的 priceLine，颜色 `rgba(160,160,160,.35)`。
- 实时价（仅动态模式）：价格序列上再画一条 `LineStyle.Dashed`、颜色 `--series-live` 的 priceLine，`title: '实时'`。
- 十字光标提示：`subscribeCrosshairMove` → 自绘 HTML tooltip（日期 + 各序列值），定位跟随鼠标，超出右边界翻转。
- 图例：自绘 HTML（色块 + 名称），点击切换对应 series 的 `applyOptions({ visible })`。
- 尺寸：`ResizeObserver` → `chart.applyOptions({ width, height })`；容器高度由 CSS 决定。
- 销毁：组件卸载/重绘前 `chart.remove()`，保留在 `el._chart` 上。
- 降级：`window.LightweightCharts` 不存在或数据为空时显示 `.chart-empty`，不抛错。

**指标详情图**：单条 `LineSeries` + 阈值 priceLine + 分位带，不画面积。

## 8. 需要改动的文件

| 文件 | 改动 |
|---|---|
| `templates/base.html` | 顶栏重构、vendor 换 LWC、footer 精简、保留全部 id 与 data 属性 |
| `templates/index.html` | 新增 hero、重排 chart/cards/evidence 区块 |
| `templates/indicator.html` | 统计区改为横排数字、图表容器、说明区 |
| `templates/settings.html` | 区块化、表格无框 |
| `static/css/styles.css` | 全量重写（约 500 行），保留所有既有类名 |
| `static/js/charts.js` | 全量重写为 LWC 封装，导出同名 `renderSeries` / `renderOverviewChart` |
| `static/js/app.js` | 卡片加分位细条；hero 数字绑定；图表容器由 canvas 改为 div；其余逻辑不动 |
| `static/vendor/lightweight-charts.standalone.production.js` | 新增 |
| `static/vendor/chart.umd.min.js` | 删除 |
| `src/btc_radar/i18n/{zh,en}.json` | 新增 hero 等约 8 个 key |
| `scripts/export_static.py` | 若新增站内链接需补改写规则（预计无需改） |
| `tests/` | 若有类名/文案断言需同步 |

## 9. 响应式与可访问性

- 断点：1200 / 1024 / 768 / 640。
- 移动端：hero 高度 70vh、标题 40px、图表 320px、卡片单列；顶栏隐藏品牌文字（只留 ₿）与 demo 徽章，**导航与语言切换必须保留**（否则手机用户进不去设置页）。
- 对比度：正文 `#f2f2f2` on `#0a0a0a` ≈ 17:1；dim `#a0a0a0` ≈ 7:1；mute `#6b6b6b` ≈ 3.6:1（仅用于 12px 以下辅助信息，不承载关键数据）。
- 焦点：`:focus-visible` 用 1px 纸白描边 + 2px offset，不使用蓝色默认。
- 动效：只保留 120ms 的颜色/位移过渡；尊重 `prefers-reduced-motion`。
- 语义：hero 巨型数字用 `<strong>`；图表容器 `role="img"` + `aria-label`；图例按钮有 `aria-pressed`。

## 10. 验收标准

1. 首页首屏（1440×900）能看到：一句话标题、巨型分数、阶段名、三列 meta。
2. 滚动到指标区时，桌面 1440×900 下 10 张卡在一个视口内完整可见（5 列 × 2 行），无需点击。
3. 价格图有真时间轴、十字光标、可缩放、4 条成本基准线；指标详情图有阈值线与分位带。
4. 详情页与设置页视觉与首页同源（同一套 token）。
5. 中英文切换、排序、range 切换、详情跳转全部正常。
6. `pytest` 129 项全过，`ruff` 全绿。
7. 静态导出后本地 `file://` 或 http 打开无 404、无 JS 报错。
8. Lighthouse 性能 ≥ 90（桌面），无布局偏移（CLS < 0.1）。

## 11. 留给实现者的决定

- 卡片分位细条的具体高度与颜色（建议 2px，`--line-strong` 轨道 + 语义色填充）。
- 图例是否默认全部显示（建议显示，点击隐藏）。
- tooltip 的具体排版（建议日期一行、序列值逐行，12px）。
- 移动端 hero 是否保留巨型数字（建议保留，缩到 56px）。
- 是否删除 Chart.js vendor 文件（建议删除，仓库更干净）。

## 12. 实现性评审的裁决

评审提出的 6 个问题，逐条定案（均为本设计的决定，非用户偏好）：

| # | 问题 | 裁决 |
|---|---|---|
| 1 | 首页价格图没有阈值数据（`OverviewChartData` 只有 `series`，无 `thresholds`） | **首页不画阈值线**。价格图表达估值靠 4 条成本基准线；阈值线与分位带只出现在指标详情图（`SeriesData` 有这两个字段）。不改 API、不把算法搬到前端。 |
| 2 | "一屏看全 10 卡"与 hero/图高冲突 | 验收改为"滚动到指标区时，桌面 1440×900 下 10 卡在一个视口内完整可见"。卡片改 **5 列 × 2 行**，正好两行无孤卡，行高约 160–180px。作品感靠字体、留白、线条，不靠减少列数。 |
| 3 | 移动端隐藏导航后设置页无入口 | **移动端保留导航与语言切换**，只隐藏品牌文字（留 ₿）与 demo 徽章。设置入口不允许丢失。 |
| 4 | 无数据时 hero 整块被隐藏，首屏空白 | hero 的 h1 与标签**常驻**；`renderStage()` 在 stage 为空时不再隐藏 `#stage-panel`，只把阶段名/分数/置信度置 "—" 并显示 `index.hero.no_data`。`#empty-state` 仍只用于卡片区。 |
| 5 | 英文 hero 文案未定稿 | 已在 §6.1 给出提议稿（"Where are we in the cycle?" 等），批准时可改。 |
| 6 | demo 徽章与数据时间的位置 | demo 徽章**保留在顶栏**（它是"数据可能延迟"的唯一提示，不能删）；`#data-time` 只保留在 hero 的 meta 行，顶栏不再重复。移动端 demo 徽章移入 hero meta 行。 |
