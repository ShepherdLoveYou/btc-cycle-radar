# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-04

首个公开发布版本。包含初始能力、视觉重设计与本次仓库门面/工程规范优化。

First public release: initial capabilities, the visual redesign, and the repository hardening pass.

### Added

- 10 个公开口径指标（MVRV Z-Score、Puell、SOPR、STH/LTH-RP、NUPL、AHR999、Mayer Multiple、Realized Price、MVRV Ratio、200W MA），注册表驱动，可下钻到单指标详情与投票明细。
  Ten published-methodology indicators with registry-driven cards, detail pages, and per-vote breakdowns.
- 五阶段周期判定（深度底部 / 积累 / 扩张 / 派发 / 狂热），缺失指标剔除后重新归一化，并输出覆盖率与置信度。
  Five-stage cycle classification with re-normalised weights, coverage, and confidence.
- FastAPI `/api/v1/*` 契约、Jinja2 + 原生 ES Module 前端、DuckDB 本地缓存、降级链与幂等采集。
  FastAPI `/api/v1/*` contract, Jinja2 + native ES Module frontend, DuckDB cache, fallback chain, and idempotent ingestion.
- GitHub Pages 静态导出脚本 `scripts/export_static.py`，可指定 `--out` 与 `--data-dir`，产物为纯 HTML/JS/JSON/CSS。
  Static exporter `scripts/export_static.py` with `--out` and `--data-dir`, producing pure HTML/JS/JSON/CSS.
- 公开站首屏与指标区截图（`docs/assets/screenshot-overview.png`、`docs/assets/screenshot-cards.png`）。
  Screenshots of the live site's first screen and indicator grid.
- `CONTRIBUTING.md`、`SECURITY.md` 与本 changelog，明确贡献流程、报告渠道与密钥约定。
  `CONTRIBUTING.md`, `SECURITY.md`, and this changelog documenting contribution flow, reporting, and secret handling.

### Changed

- 视觉重设计：深色主题、阶段 Hero 区、价格周期图（TradingView Lightweight Charts，本地 vendor 断网可用）、核心指标卡片、投票明细表与响应式布局。
  Visual redesign: dark theme, stage hero, price cycle chart powered by TradingView Lightweight Charts (vendored for offline use), indicator cards, vote table, and responsive layout.
- README 重排为 12 个编号双语章节（§0 目录 + §1–§11 内容），顶部 5 枚 badge、一句话定位、Demo 链接与首屏截图；代码块中英共用一份。
  README reorganised into 12 numbered bilingual sections (§0 contents + §1–§11), five badges, one-line positioning, Demo link, and first-screen screenshot; code blocks are shared between languages.
- 静态导出测试改为在 `tmp_path` 自造种子 DuckDB 并通过 `--data-dir` 读取，删除 `pytest.skip` 与环境锁探测，CI 与本地均真实执行。
  Static export test now seeds a temporary DuckDB in `tmp_path` via `--data-dir`; `pytest.skip` and lock probing were removed, so it really runs in CI and locally.
- 修复 `src/btc_radar` 的 mypy 基线错误，不依赖 `ignore_errors` / `# type: ignore`；CI 在 ruff 之后加入 `mypy` 门禁。
  Resolved the mypy baseline in `src/btc_radar` without `ignore_errors` / `# type: ignore`; CI now gates on `mypy` after ruff.
- Actions 升级到当前稳定主版本，消除 Node 20 deprecated 注解。
  GitHub Actions upgraded to current stable majors, removing Node 20 deprecation notices.

### Fixed

- 静态导出在 CI 空数据目录下因 `/api/v1/snapshot` 返回 503 而失败的问题。
  Static export failing in CI because `/api/v1/snapshot` returned 503 with an empty data directory.
- YAML 参数解包得到的 `object` 参与数值/整数转换时的类型错误，改为带运行时校验收窄。
  Type errors from YAML-unpacked `object` values used as numbers/ints, now narrowed with runtime validation.
- `date | None` 参与减法、`health` 字符串与 Literal 不匹配、`dict` 不变性等类型问题。
  `date | None` arithmetic, `health` string vs Literal mismatch, and `dict` invariance type issues.

[0.1.0]: https://github.com/ShepherdLoveYou/btc-cycle-radar/releases/tag/v0.1.0
