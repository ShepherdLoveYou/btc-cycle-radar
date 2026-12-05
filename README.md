# BTC Cycle Radar

[![CI](https://github.com/ShepherdLoveYou/btc-cycle-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/ShepherdLoveYou/btc-cycle-radar/actions/workflows/ci.yml) [![Pages](https://img.shields.io/badge/pages-live-brightgreen)](https://shepherdloveyou.github.io/btc-cycle-radar/) [![License](https://img.shields.io/badge/license-AGPL--3.0--only-blue)](LICENSE) [![Python](https://img.shields.io/badge/python-3.13-blue)](pyproject.toml) [![Tests](https://img.shields.io/badge/tests-160%2B%20passed-brightgreen)](https://github.com/ShepherdLoveYou/btc-cycle-radar/actions/workflows/ci.yml)

> 一个可自托管、可解释的比特币链上周期雷达：把 10 个指标压成一次可追溯的投票，回答「现在处于周期哪一段」。 / A self-hostable, explainable Bitcoin on-chain cycle radar: ten indicators distilled into one traceable vote that answers "where are we in the cycle?"

[在线 Demo ↗ / Live Demo ↗](https://shepherdloveyou.github.io/btc-cycle-radar/)

![首屏截图：阶段判定与价格周期](docs/assets/screenshot-overview.png)

---

## 0. 目录 / Contents

- [1. 为什么做这个 / Why](#1-为什么做这个--why)
- [2. 快速开始 / Quick Start](#2-快速开始--quick-start)
- [3. 架构 / Architecture](#3-架构--architecture)
- [4. 核心指标 / Indicators](#4-核心指标--indicators)
- [5. 新增指标 / Add an Indicator](#5-新增指标--add-an-indicator)
- [6. 新增数据源 / Add a Provider](#6-新增数据源--add-a-provider)
- [7. 配置 / Configuration](#7-配置--configuration)
- [8. 运维约束 / Operational Notes](#8-运维约束--operational-notes)
- [9. 依赖与许可证 / Licenses](#9-依赖与许可证--licenses)
- [10. 开发与持续集成 / Development and CI](#10-开发与持续集成--development-and-ci)
- [11. 免责声明 / Disclaimer](#11-免责声明--disclaimer)

---

## 1. 为什么做这个 / Why

市面上的「牛熊指标」大多是单点阈值：一个数字越过某条线就喊顶或喊底。本项目选择另一条路——把 10 个互相独立的链上/价格指标各自投出 −2 到 +2 的一票，再按权重合成一个分数，最后映射到五个阶段。它更像一张**专家打分卡**，而不是预测模型：每一票、每一项权重、每一次缺失剔除都可以在页面上查到，而不是黑箱给出一个「必涨/必跌」的结论。

**EN**

Most "cycle indicators" reduce the market to a single threshold: cross a line and the top or bottom is declared. This project takes a different route: ten independent on-chain and price indicators each cast a vote from −2 to +2, which are weighted into one score and mapped to five stages. It behaves like an **expert scorecard**, not a prediction model — every vote, weight, and dropped indicator is traceable in the UI instead of hiding behind a "guaranteed" call.

---

## 2. 快速开始 / Quick Start

### 方式 A：Docker（推荐，零依赖） / Option A: Docker (Recommended, Zero Dependencies)

三步启动：**克隆 → 启动 → 打开**。30 秒内可访问首页；首次拉数在后台进行，页面先展示缓存/空态，不阻塞访问。

**EN**

Three steps: **clone → start → open**. The homepage is reachable within 30 seconds; the first ingestion runs in the background while the UI shows cached or empty states.

```bash
git clone <repo-url> btc-cycle-radar   # 1. 克隆仓库
cd btc-cycle-radar
cp .env.example .env                   # 可留空：默认全部使用免 key 数据源
docker compose up -d                   # 2. 启动服务
# 3. 浏览器打开 http://127.0.0.1:8000
```

### 方式 B：本地 uv / Option B: Local uv

本地开发直接用 uv 起服务；断网、无 key 也能跑。

**EN**

For local development, start the server directly with uv. It works offline and without any API key.

```bash
uv venv && uv sync --all-extras
uv run uvicorn btc_radar.main:app --host 127.0.0.1 --port 8000 --workers 1
```

> **必须 `--workers 1`**：DuckDB 是单写者，多 worker 会破坏写入串行化（详见 §8）。

### 方式 C：跑测试 / Option C: Run Tests

测试全离线、无需任何 key；默认不执行标记 `network` 的用例。

**EN**

The test suite is fully offline and needs no API key; `network`-marked cases are skipped by default.

```bash
uv run pytest -q
```

---

## 3. 架构 / Architecture

```
L5 表现层   Jinja2 模板 + 原生 ES Module + Lightweight Charts（本地 vendor，断网可用）
L4 接口层   FastAPI：/api/v1/*（Pydantic 响应模型 = 对外契约）
L3 应用层   services/：ingest（降级链 + 幂等）、snapshot（分位→投票→阶段）、sources、refresh
L2a 领域层  domain/：纯函数（指标、扩展窗口分位、加权投票、阶段判定），禁止 I/O
L2b 数据层  cache/（DuckDB）+ providers/（mempool / bgeometrics / eodhd，统一 Protocol）
L1 数据源   openbb_mempool / openbb_bgeometrics / openbb_eodhd（OpenBB Provider 契约）
```

设计要点：

- **依赖倒置**：上层只依赖 `providers/base.py` 的 `PriceSource` / `OnChainSource` Protocol；领域层永不 `import openbb / duckdb / httpx`。
- **OpenBB 只作 SDK**：使用 `Fetcher` / `Provider` 契约与错误体系，**不初始化 `obb` Platform 单例**（启动预算与零配置约束）。若环境装不上 `openbb-core`，provider 包内的 ImportError 守卫会让其退化为纯 HTTP 客户端，应用功能不受影响。
- **降级矩阵**：价格 `mempool → eodhd（需 key）→ DuckDB 缓存（stale）`；链上 `bgeometrics → DuckDB 缓存（stale）→ N/A`。**上游 429 永不透传给浏览器。**
- **可解释**：阶段 = 指标投票（−2..+2）加权平均；缺失指标从分母剔除并重新归一化，覆盖率 <60% 时置信度降为 `low`。

**EN**

Key design points:

- **Dependency inversion**: upper layers depend only on the `PriceSource` / `OnChainSource` protocols in `providers/base.py`; the domain layer never imports `openbb`, `duckdb`, or `httpx`.
- **OpenBB as SDK only**: we use its `Fetcher` / `Provider` contracts and error model without initialising the `obb` Platform singleton, keeping startup cheap and zero-config. If `openbb-core` is unavailable, provider packages fall back to plain HTTP clients.
- **Fallback matrix**: price `mempool → eodhd (key required) → DuckDB cache (stale)`; on-chain `bgeometrics → DuckDB cache (stale) → N/A`. **Upstream 429s are never forwarded to the browser.**
- **Explainability**: stage = weighted average of votes (−2..+2); missing indicators are excluded from the denominator and re-normalised, and confidence drops to `low` below 60% coverage.

分层依赖的可视化（完整时序图见 [`docs/architecture/2026-12-03-btc-cycle-radar-architecture.md` §5](docs/architecture/2026-12-03-btc-cycle-radar-architecture.md)）：

**EN**

Layer dependencies at a glance (the full sequence diagram lives in [`docs/architecture/2026-12-03-btc-cycle-radar-architecture.md` §5](docs/architecture/2026-12-03-btc-cycle-radar-architecture.md)):

```mermaid
flowchart TD
    U[浏览器 / Jinja2 页面] --> API["L4 接口层<br/>FastAPI /api/v1/*"]
    API --> SVC["L3 应用层<br/>ingest · snapshot · refresh · sources"]
    SVC --> DOM["L2a 领域层（纯函数，无 I/O）<br/>indicators · percentile · stage · weights"]
    SVC --> CACHE["L2b 数据层<br/>DuckDB cache + providers (Protocol)"]
    CACHE --> MP["mempool.space（免 key）"]
    CACHE --> BG["BGeometrics（免 key，10 req/h）"]
    CACHE --> EOD["EODHD（可选 key）"]
    DOM -. 注册表驱动 .-> API
```

---

## 4. 核心指标 / Indicators

10 个指标全部为公开口径；「投票依据」决定它走绝对阈值还是扩展窗口分位。

**EN**

All ten indicators use published methodologies. The "vote basis" column decides whether an indicator is mapped through absolute bands or an expanding-window percentile.

| # | 指标 ID / ID | 中文名 / Name (zh) | 英文名 / Name (en) | 单位 / Unit | 来源 / Source | 投票依据 / Vote basis | 公式 / Formula |
|---|---|---|---|---|---|---|---|
| 1 | `puell` | 普尔倍数 | Puell Multiple | x | BGeometrics | 绝对阈值 | 矿工日收入 / 365 日均值 |
| 2 | `sopr` | 花费产出利润率 | SOPR | ratio | BGeometrics | 绝对阈值 | 花费输出价值 / 创建时价值（含 STH/LTH 子线） |
| 3 | `sth_lth_rp` | 短/长期持有者实现价 | STH/LTH Realized Price | ratio | BGeometrics | 分位 | 卡片主值 = `sth_rp / lth_rp` |
| 4 | `mvrv_z` | 市值实现价值 Z 分数 | MVRV Z-Score | zscore | BGeometrics | 绝对阈值 | (市值 − 实现市值) / 市值标准差 |
| 5 | `ahr999` | AHR999 囤币指标 | AHR999 | index | 自建（价格） | 绝对阈值 | (P / MA200) × (P / fit(d))，`fit(d)=10^(a+b·log10 d)` |
| 6 | `mayer` | 迈耶倍数 | Mayer Multiple | x | 自建（价格） | 绝对阈值 | P / SMA200 |
| 7 | `realized_price` | 实现价格 | Realized Price | usd | BGeometrics | 分位 | 全市场平均持仓成本 |
| 8 | `nupl` | 净未实现盈亏 | NUPL | ratio | BGeometrics | 分位 | (市值 − 实现市值) / 市值 |
| 9 | `mvrv_ratio` | 市值实现价值比率 | MVRV Ratio | x | BGeometrics | 分位 | 市值 / 实现市值 |
| 10 | `ma200w` | 200 周均线位置 | 200W MA Ratio | ratio | 自建（价格） | 分位 | 卡片主值 = P / SMA1400 |

阶段分界（`config/weights.yaml` 可改）：

**EN**

Stage boundaries (editable in `config/weights.yaml`):

| 分数区间 / Score range | 阶段 / Stage |
|---|---|
| `score ≤ -1.2` | 深度底部 / Capitulation |
| `-1.2 < score ≤ -0.35` | 积累 / Accumulation |
| `-0.35 < score ≤ 0.35` | 扩张 / Markup |
| `0.35 < score ≤ 1.2` | 派发 / Distribution |
| `score > 1.2` | 狂热 / Euphoria |

每个指标的公式、数据来源与已知局限见 [`docs/indicators.md`](docs/indicators.md)。

**EN**

Formulas, sources, and known limitations of each indicator are documented in [`docs/indicators.md`](docs/indicators.md).

---

## 5. 新增指标 / Add an Indicator

不改 API 与前端核心代码即可完成，三步：

1. 在 `src/btc_radar/domain/indicators/<id>.py` 写纯函数并用 `@register_indicator(IndicatorSpec(...))` 注册；
2. 在 `src/btc_radar/i18n/zh.json` 与 `en.json` 加 `indicator.<id>.{name,short,desc,formula,unit}`；
3. 在 `config/weights.yaml` 的 `indicators:` 下加该指标的 `weight` 与 `vote_basis`（绝对阈值再加 `absolute_bands`）。

API 路由、快照组装与前端卡片全部由注册表驱动，无需改动。`tests/integration/test_registry_extensibility.py` 会自动验证这一点。

**EN**

No changes to the API or frontend core are required — three steps:

1. Write a pure function in `src/btc_radar/domain/indicators/<id>.py` and register it with `@register_indicator(IndicatorSpec(...))`.
2. Add `indicator.<id>.{name,short,desc,formula,unit}` to both `src/btc_radar/i18n/zh.json` and `en.json`.
3. Add the indicator's `weight` and `vote_basis` under `indicators:` in `config/weights.yaml` (plus `absolute_bands` for absolute-threshold voting).

API routes, snapshot assembly, and frontend cards are all registry-driven. `tests/integration/test_registry_extensibility.py` verifies this automatically.

---

## 6. 新增数据源 / Add a Provider

1. 新建 `src/openbb_<name>/`（`parse.py` 只做纯解析，不 import openbb；`models/` 里放 `Fetcher`；`__init__.py` 用 ImportError 守卫注册 `Provider`）；
2. 在 `src/btc_radar/providers/` 实现 `PriceSource` 或 `OnChainSource` Protocol；
3. 在 `providers/registry.py` 注册并加入降级链；
4. 用 `tests/fixtures/` 录制上游响应，补 `tests/unit/test_parse_<name>.py`。

**EN**

1. Create `src/openbb_<name>/` (`parse.py` does pure parsing without importing openbb; `Fetcher` lives in `models/`; `__init__.py` registers the `Provider` behind an ImportError guard).
2. Implement the `PriceSource` or `OnChainSource` protocol under `src/btc_radar/providers/`.
3. Register it in `providers/registry.py` and add it to the fallback chain.
4. Record upstream responses in `tests/fixtures/` and add `tests/unit/test_parse_<name>.py`.

---

## 7. 配置 / Configuration

| 环境变量 / Variable | 必填 / Required | 说明 / Description |
|---|---|---|
| `EODHD_API_KEY` | 否 / No | 可选价格增强；不填则只用 mempool |
| `BGEOMETRICS_API_KEY` | 否 / No | 免费档免 key；付费档填此值解锁更长历史 |
| `DEMO_MODE` | 否 / No | `1` = 只读 demo（禁用配置重载、隐藏设置按钮） |
| `TZ_DISPLAY` | 否 / No | 展示时区标签，默认 `UTC`（数据本身始终 UTC 自然日） |
| `LOG_LEVEL` | 否 / No | 默认 `INFO` |
| `DATA_DIR` | 否 / No | DuckDB 存放目录，默认 `./data` |
| `BGEOMETRICS_HOURLY_LIMIT` | 否 / No | 免费档默认 `10`，付费档可调大 |

`.env.example` 只有键名没有值。仓库内不得出现任何真实 key；提交前请自行 `git grep -nE "api[_-]?key"` 复查。

**EN**

`.env.example` contains key names only, never values. No real credential may enter the repository; before committing, run `git grep -nE "api[_-]?key"` to double-check.

---

## 8. 运维约束 / Operational Notes

- **DuckDB 单写者**：`uvicorn --workers 1`，后台刷新为进程内 `asyncio` 任务，写操作经 `asyncio.Lock` 串行化。需要多副本请改用 Postgres（非目标）。
- **BGeometrics 免费档 10 请求/小时**：内置 TokenBucket + 指数退避（1s/2s/4s，最多 3 次）；单次采集控制在 10 个序列以内；同日重复启动不重复消耗配额。
- **数据日期 ≠ 当前日期**：所有卡片展示的是数据实际日期（`as_of`），顶栏统一展示。
- **日志**：单行 JSON，字段固定（`ts/level/logger/event/source/endpoint/status_code/latency_ms/cache_hit/rows/indicator_id/request_id/error`），`error` 只记异常类名，不含 URL。

**EN**

- **DuckDB is single-writer**: run `uvicorn --workers 1`; background refresh is an in-process `asyncio` task and all writes are serialised with `asyncio.Lock`. Move to Postgres if you need multiple replicas (out of scope).
- **BGeometrics free tier: 10 requests/hour**: built-in TokenBucket plus exponential backoff (1s/2s/4s, up to 3 retries); at most ten series per collection run; restarting on the same day does not re-spend quota.
- **Data date ≠ today**: every card shows the actual data date (`as_of`), also surfaced in the top bar.
- **Logs**: single-line JSON with a fixed field set (`ts/level/logger/event/source/endpoint/status_code/latency_ms/cache_hit/rows/indicator_id/request_id/error`); `error` records only the exception class, never a URL.

---

## 9. 依赖与许可证 / Licenses

| 组件 / Component | 许可证 / License |
|---|---|
| 本项目 / This project | **AGPL-3.0-only**（见 `LICENSE`） |
| `openbb-core` | AGPL-3.0-only |
| `openbb-eodhd`（vendored 于 `src/openbb_eodhd/`） | AGPL-3.0-only |
| TradingView Lightweight Charts 5.3.0（vendored 于 `static/vendor/`） | Apache-2.0 |
| FastAPI / uvicorn / Jinja2 / DuckDB / pandas / numpy / pydantic / httpx | MIT / BSD / Apache-2.0 |

上游归属详见 `NOTICE`。AGPL 传染性要求：若你修改本项目并通过网络提供服务，必须向使用者提供对应源码。

**EN**

Upstream attributions are listed in `NOTICE`. AGPL's network clause: if you modify this project and serve it over a network, you must make the corresponding source available to users.

---

## 10. 开发与持续集成 / Development and CI

```bash
uv run pytest -q                 # 断网、无 key 可跑（默认跳过 network 用例）
uv run ruff check .              # lint
uv run mypy src/btc_radar        # 类型门禁
uv run pytest --cov=btc_radar.domain --cov-report=term-missing -q
```

- `.github/workflows/ci.yml`：`push` / `pull_request` 触发，依次执行
  `uv sync --frozen --all-extras` → `ruff check` → `mypy` → 带覆盖率的 `pytest` → gitleaks 密钥扫描。
  测试不依赖网络或任何 API key。
- `.github/workflows/demo.yml`：每日 UTC 02:00（可手动触发）刷新 DuckDB 并打包 demo 产物；
  `DEMO_MODE=1` 下配置重载返回 403、设置页隐藏重载按钮，workflow 会验证该契约未被破坏。
- 指标口径、AHR999 拟合参数与端点验证记录见 [`docs/indicators.md`](docs/indicators.md)。
- 开发期一次性脚本**默认不联网**，需显式传 `--allow-network`：
  `scripts/spike_bgeometrics.py`（≤3 次请求确认 slug）、
  `scripts/record_fixtures.py`（录制上游响应到 `tests/fixtures/`，裁剪约 30 行）。
- 贡献指南、变更记录与安全策略：[`CONTRIBUTING.md`](CONTRIBUTING.md) · [`CHANGELOG.md`](CHANGELOG.md) · [`SECURITY.md`](SECURITY.md)。

**EN**

- `.github/workflows/ci.yml` runs on `push` / `pull_request`: `uv sync --frozen --all-extras` → `ruff check` → `mypy` → `pytest` with coverage → gitleaks secret scan. Tests need neither network nor API keys.
- `.github/workflows/demo.yml` refreshes DuckDB and packages a demo bundle daily at 02:00 UTC (also manually triggerable); with `DEMO_MODE=1`, config reload returns 403 and the settings page hides the reload button — the workflow asserts this contract.
- Indicator definitions, AHR999 fit parameters, and endpoint validation notes live in [`docs/indicators.md`](docs/indicators.md).
- One-off dev scripts are **offline by default**; pass `--allow-network` explicitly: `scripts/spike_bgeometrics.py` (≤3 requests to confirm slugs) and `scripts/record_fixtures.py` (records upstream responses into `tests/fixtures/`, trimmed to ~30 lines).
- Contributor guide, changelog, and security policy: [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`CHANGELOG.md`](CHANGELOG.md) · [`SECURITY.md`](SECURITY.md).

---

## 11. 免责声明 / Disclaimer

本项目仅用于研究与教育目的，**不构成任何投资建议**，不提供交易执行、策略回测或收益承诺。链上数据来自第三方免费/付费 API，可能存在延迟、缺失或口径差异；阶段判断是规则化启发式结果，不是预测模型。使用风险自负。

**EN**

This project is for research and educational purposes only and **does not constitute investment advice**. On-chain data comes from third-party APIs and may be delayed, incomplete, or defined differently across providers. The stage classification is a rule-based heuristic, not a predictive model. Use at your own risk.
