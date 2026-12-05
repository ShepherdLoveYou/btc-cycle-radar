# BTC Cycle Radar — 系统设计与任务分解

| 项 | 内容 |
|---|---|
| 文档版本 | v1.0 |
| 日期 | 2026-12-03 |
| 作者 | 高见远（Gao）· 架构师 |
| 上游输入 | `docs/superpowers/specs/2026-12-03-btc-cycle-radar-design.md`（已批准）、`docs/prd/2026-12-03-btc-cycle-radar-prd.md`（v1.0） |
| 状态 | 待评审 |
| 目标读者 | 工程师、QA、开源贡献者 |
| 适用范围 | 首批 P0-01 ~ P0-13；P1/P2 只做架构预留 |

---

## 0. 一页结论（TL;DR）

| 决策点 | 结论 | 一句话理由 |
|---|---|---|
| OpenBB 角色 | **硬依赖 `openbb-core`（仅作 SDK），不引导 `obb` Platform 单例** | 复用 provider 规范/标准模型/错误体系，同时保住 30 秒启动 |
| Provider 抽象 | **自有 `Protocol` 为唯一内部契约**；OpenBB `Fetcher` 是实现该契约的其中一种载体 | DIP：领域层永不 import openbb，单测可注入 fake |
| 价格源降级 | `mempool` → `eodhd`（仅当配了 key）→ `DuckDB 缓存（标记 stale）` | 零配置可跑 + 永不白屏 |
| 链上源降级 | `bgeometrics` → `DuckDB 缓存（标记 stale）` → 该指标 N/A | 429 不打穿到前端 |
| 前端 | **Jinja2 服务端渲染页面骨架 + 原生 ES Module + Chart.js（本地 vendor）**；**不引入 HTMX** | 断网可用、首屏体积可控、交互全在客户端 |
| i18n | **服务端只输出 key + 客户端用 JSON 词典翻译**（词典文件同时供 SSR 首屏与切换） | 切换零刷新、API 保持语言无关 |
| DuckDB schema | **价格宽表 + 指标长表（tidy）** | 新增指标零 DDL 迁移（US-7） |
| 测试 | 录制式 fixture + `FakeSource` 实现 Protocol；纯函数注入 `today`，不装时间库 | 100% 离线（P0-12） |
| 部署 | 单进程 uvicorn（`--workers 1`）+ 进程内 asyncio 刷新任务 | DuckDB 单写者约束 |

---

## 1. 实现方案总览

### 1.1 分层落地

```
┌───────────────────────────────────────────────────────────────────────┐
│ L5 表现层   Jinja2 模板 + static/（ES Module + Chart.js vendor）       │
│            职责：渲染骨架、调 /api/v1/*、客户端 i18n 切换              │
└──────────────────────────────┬────────────────────────────────────────┘
                               │ JSON over HTTP
┌──────────────────────────────▼────────────────────────────────────────┐
│ L4 接口层   btc_radar/api/                                            │
│            - routes_pages.py  (GET /, /indicator/{id}, /settings)     │
│            - routes_api.py    (GET /api/v1/*)                         │
│            - schemas.py       (Pydantic 响应模型 = 对外契约)           │
│            职责：鉴权/白名单校验/序列化/HTTP 状态码映射。无业务逻辑。   │
└──────────────────────────────┬────────────────────────────────────────┘
                               │
┌──────────────────────────────▼────────────────────────────────────────┐
│ L3 应用层   btc_radar/services/                                       │
│            - snapshot.py   编排：取数→算分位→投票→组装快照             │
│            - ingest.py     编排：降级链→落库→幂等（按自然日）           │
│            - sources.py    数据源健康聚合                              │
│            职责：用例编排、事务边界、缓存读写时机。                    │
└───────────────┬───────────────────────────────┬───────────────────────┘
                │                               │
┌───────────────▼──────────────┐  ┌─────────────▼───────────────────────┐
│ L2a 领域层（纯函数，无 I/O）  │  │ L2b 数据访问层                       │
│ btc_radar/domain/            │  │ btc_radar/cache/   (DuckDB)         │
│ - registry.py  指标注册表     │  │ btc_radar/providers/ (上游适配)      │
│ - indicators/*.py 派生指标    │  │                                     │
│ - percentile.py 扩展窗口分位  │  │                                     │
│ - stage.py     投票/聚合      │  │                                     │
│ - weights.py   YAML schema    │  │                                     │
└──────────────────────────────┘  └─────────────┬───────────────────────┘
                                                 │ Protocol 契约
┌────────────────────────────────────────────────▼───────────────────────┐
│ L1 数据源层                                                            │
│  providers/mempool.py      → openbb_mempool   (Fetcher)   价格（免 key）│
│  providers/bgeometrics.py  → openbb_bgeometrics (Fetcher) 链上（免 key）│
│  providers/eodhd.py        → openbb-eodhd 扩展 (Fetcher)  价格增强（需 key）│
│  三者统一实现 PriceSource / OnChainSource Protocol                     │
└────────────────────────────────────────────────────────────────────────┘
```

### 1.2 OpenBB 的确切角色（硬依赖，但只作 SDK）

**结论：`openbb-core` 是硬依赖；OpenBB Platform（`obb` 单例、动态路由、`user_settings.json`）不是依赖。**

| 我们用的 OpenBB 部分 | 用途 | 是否必须 |
|---|---|---|
| `openbb_core.provider.abstract.fetcher.Fetcher` | provider 实现的基类契约（`transform_query` / `aextract_data` / `transform_data` 三段式） | ✅ 是 |
| `openbb_core.provider.abstract.provider.Provider` | 在 `__init__.py` 中注册，使包可被 `obb` 发现（开源贡献物属性） | ✅ 是（但不被 app 调用） |
| `openbb_core.provider.utils.errors`（`OpenBBError` / `EmptyDataError` / `UnauthorizedError`） | 统一的错误分类，与我们 `providers/errors.py` 一一映射 | ✅ 是 |
| `openbb_core.app.model.*`、`obb` 单例、`/api/v1` 自动路由 | 不使用 | ❌ 否 |
| `openbb` 元包（数百个 extension） | 不使用 | ❌ 否（体积灾难） |

**为什么不引导 `obb` 单例**（三条硬理由）：

1. **启动预算**：`obb` 首次导入要扫描全部 entry-points、构建动态 pydantic 模型树，冷启动 3–6 s；P0-01 要求容器 30 s 内 `GET /` 200，留给数据拉取的预算很紧。
2. **零配置冲突**：Platform 默认读 `~/.openbb_platform/user_settings.json` 管理 credentials，与「`.env` 注入 + 容器只读」冲突。
3. **可测性**：直接调用 `Fetcher.fetch_data()` 是纯 async 函数调用，可被 `pytest` 直接 await；`obb` 需要全局状态，测试隔离成本高。

**为什么仍然保留 `Provider` 注册**：使 `openbb_mempool` / `openbb_bgeometrics` 同时是**可安装进 OpenBB Platform 的标准 provider**，这是对开源生态的真实贡献，也让「新增数据源 = 新增 provider」（OCP）可被外部验证。

**为什么不是「可选依赖」**：`openbb-core` 的传递依赖（fastapi、uvicorn、pandas、pydantic、aiohttp、python-dotenv、websockets）几乎与本项目所需 100% 重叠，边际安装成本 ≈ 30 MB / 8 s，换来契约统一与生态兼容，划算。若做成可选，则两套取数路径要长期双维护，违反 DRY。

### 1.3 方案对比（为什么不是别的）

| 备选 | 优点 | 否决理由 |
|---|---|---|
| A. 直接依赖 `obb` 单例 + 自动路由 | 零代码写 API | 启动 3–6 s、credentials 体系冲突、响应模型被 OpenBB 标准模型锁死，无法承载「阶段判断」这类自定义聚合 |
| B. 完全不用 OpenBB，纯 httpx | 最轻 | 违背用户明确要求；provider 可插拔要自己造一套 |
| C. 用 `openbb` 元包 | 全 provider 可用 | 镜像 > 1 GB，CI 不可接受 |
| **D. `openbb-core` 作 SDK + 自有 Protocol + 自有 FastAPI（已选）** | 启动快、契约清晰、生态兼容 | 需要写一层薄适配（约 60 行/源） |

---

## 2. 框架与依赖选型

### 2.1 运行时依赖

| 包 | 版本范围 | 用途 | 许可证 |
|---|---|---|---|
| `openbb-core` | `>=1.6,<3` | Provider/Fetcher 契约、标准模型、错误体系 | AGPL-3.0-only |
| `fastapi` | `>=0.115,<1` | HTTP 路由、依赖注入、OpenAPI | MIT |
| `uvicorn[standard]` | `>=0.30,<1` | ASGI 服务器（单 worker） | BSD-3-Clause |
| `jinja2` | `>=3.1,<4` | 服务端页面模板 | BSD-3-Clause |
| `duckdb` | `>=1.1,<2` | 本地列存缓存 | MIT |
| `pandas` | `>=2.2,<3` | DataFrame 计算（OpenBB 标准输出类型） | BSD-3-Clause |
| `numpy` | `>=1.26,<3` | 数值/分位计算 | BSD-3-Clause |
| `pydantic` | `>=2.7,<3` | 配置与响应 schema | MIT |
| `pydantic-settings` | `>=2.3,<3` | `.env` → 强类型 Settings | MIT |
| `pyyaml` | `>=6.0.1,<7` | `weights.yaml` 解析 | MIT |
| `httpx` | `>=0.27,<1` | 非 OpenBB 路径的直连 HTTP（健康检查、spike 脚本） | BSD-3-Clause |
| `aiohttp` | `>=3.9,<4` | OpenBB `amake_request` 底层（显式声明，避免依赖漂移） | Apache-2.0 |
| `python-dotenv` | `>=1.0,<2` | `.env` 读取（`pydantic-settings` 后端） | BSD-3-Clause |
| `python-multipart` | `>=0.0.9` | FastAPI 表单依赖（预留给 P1 导出） | Apache-2.0 |
| `orjson` | `>=3.10,<4` | JSON 序列化提速（图表数据量大） | MIT / Apache-2.0 双许可 |

> **不引入**：`polars`（与 pandas 双栈无收益）、`structlog`/`loguru`（自写 30 行 JSON formatter 即可）、`freezegun`/`time-machine`（改为注入 `today: date`）、`sqlalchemy`（DuckDB 直连更简单）、`apscheduler`（单个 asyncio 循环任务足够）。

### 2.2 开发依赖

| 包 | 版本范围 | 用途 | 许可证 |
|---|---|---|---|
| `pytest` | `>=8.0,<9` | 测试 | MIT |
| `pytest-asyncio` | `>=0.23,<1` | async fetcher 测试 | Apache-2.0 |
| `pytest-cov` | `>=5,<7` | 覆盖率（P0-12 要求领域层 ≥80%） | MIT |
| `ruff` | `>=0.6,<1` | lint + format | MIT |
| `mypy` | `>=1.11,<2` | 类型检查（可选，CI 非阻塞） | MIT |
| `uv` | `>=0.4` | 依赖与虚拟环境管理 | MIT / Apache-2.0 |

### 2.3 前端资源（vendored，不走 CDN）

| 资源 | 版本 | 体积 | 许可证 | 放置 |
|---|---|---|---|---|
| Chart.js | `4.4.x` (UMD) | ~205 KB | MIT | `static/vendor/chart.umd.min.js` + `LICENSE.chartjs` |
| Chart.js date adapter | 不引入 | — | — | 用 category 轴 + 预格式化标签，避免额外依赖 |

> **为什么 vendor 而不是 CDN**：P0-07 要求断网时页面仍可用；P0-01 要求零配置；公开 demo 也不应依赖第三方 CDN 可用性。总首屏 JS ≈ 205 + 25 = 230 KB < 500 KB 预算（PRD §7.1）。

### 2.4 为什么不用 HTMX

| 交互 | HTMX 收益 | 实际实现 |
|---|---|---|
| 语言切换 | 无（需局部刷新，反而不满足「即时生效」） | 客户端 JSON 词典重渲染 |
| 「查看判断依据」展开 | 低（数据已在 snapshot 响应里） | `<details>` 原生元素，零 JS |
| 图表 1Y/3Y/全部 | 无（需重绘 canvas） | 客户端切片 + `chart.update()` |
| 设置页「重新加载配置」 | 中 | 一次 `fetch POST` + toast |

结论：4 个交互中 3 个本质是客户端状态变更，HTMX 只会多引入 14 KB 与一套非标准属性。**不引入。**

---

## 3. 文件列表

### 3.1 目录树

```
btc-cycle-radar/
├── pyproject.toml                     # uv 项目、依赖、ruff/pytest 配置、entry-points、AGPL-3.0
├── uv.lock                            # 锁定解析结果（提交入库）
├── .python-version                    # 3.13
├── .env.example                       # 仅键名：EODHD_API_KEY / BGEOMETRICS_API_KEY / DEMO_MODE / TZ_DISPLAY
├── .gitignore                         # .env / *.duckdb / data/ / .venv / __pycache__
├── .dockerignore
├── LICENSE                            # AGPL-3.0-only 全文
├── NOTICE                             # 上游 AGPL 组件归属（openbb-core、openbb-eodhd、Chart.js）
├── README.md                          # 中英双语：3 步启动、架构图、指标公式、新增指标/Provider 步骤、免责声明
├── Dockerfile                         # python:3.13-slim 多阶段，非 root，HEALTHCHECK
├── docker-compose.yml                 # 单服务，volumes: ./data:/app/data，ports 127.0.0.1:8000
├── config/
│   └── weights.yaml                   # 指标权重、绝对阈值表、分位窗口、阶段分界（P0-09）
├── src/
│   ├── btc_radar/
│   │   ├── __init__.py                # __version__，包元信息
│   │   ├── main.py                    # uvicorn 入口：create_app() + lifespan（初始化 DB、启动刷新任务）
│   │   ├── config.py                  # Settings(pydantic-settings)：路径、TTL、demo 模式、日志级别
│   │   ├── logging.py                 # JsonFormatter + get_logger()，统一字段（见 §7.3）
│   │   ├── constants.py               # 指标类别/单位/阶段枚举、精度规则常量
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── app.py                 # FastAPI 实例、中间件、异常处理器、静态挂载、模板引擎
│   │   │   ├── deps.py                # 依赖注入：get_store / get_snapshot_service / get_settings
│   │   │   ├── routes_pages.py        # GET / 、/indicator/{id} 、/settings （HTML）
│   │   │   ├── routes_api.py          # GET /api/v1/* 、POST /api/v1/config/reload
│   │   │   ├── schemas.py             # 对外响应 Pydantic 模型（Snapshot/Stage/Series/SourceStatus）
│   │   │   └── errors.py              # 领域异常 → HTTP 状态码映射表 + error body 构造
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── snapshot.py            # 组装快照：读库→分位→投票→阶段→卡片视图模型
│   │   │   ├── ingest.py              # 采集编排：降级链、按自然日幂等、部分失败隔离
│   │   │   ├── sources.py             # 数据源健康聚合（状态、最近成功时间、能力、是否需 key）
│   │   │   └── refresh.py             # 进程内 asyncio 后台刷新调度（TTL 判断，P0-07/Q5）
│   │   ├── domain/                    # 纯函数，禁止 import openbb / httpx / duckdb
│   │   │   ├── __init__.py
│   │   │   ├── registry.py            # IndicatorSpec + register_indicator 装饰器 + 自动发现
│   │   │   ├── models.py              # Vote / StageResult / IndicatorPoint / Window（dataclass）
│   │   │   ├── percentile.py          # 扩展窗口分位、分位带、最小样本校验
│   │   │   ├── stage.py               # vote 映射 + 加权聚合 + 覆盖率归一 + 置信度
│   │   │   ├── weights.py             # WeightsConfig(pydantic) + load_weights()（缺键显式报错）
│   │   │   └── indicators/
│   │   │       ├── __init__.py        # pkgutil 自动导入本目录所有模块
│   │   │       ├── _common.py         # 公共工具：sma、rolling、安全除法
│   │   │       ├── ahr999.py          # AHR999 纯函数
│   │   │       ├── mayer.py           # Mayer Multiple = price / SMA200
│   │   │       └── ma200w.py          # 200 周均线 + price/ma200w 比率
│   │   ├── providers/                 # 数据源适配（依赖 Protocol，不依赖领域层）
│   │   │   ├── __init__.py
│   │   │   ├── base.py                # PriceSource / OnChainSource Protocol + 数据类
│   │   │   ├── errors.py              # SourceUnavailable/RateLimited/AuthError/SchemaError
│   │   │   ├── throttle.py            # TokenBucket（10/h）+ 指数退避重试装饰器
│   │   │   ├── registry.py            # 源注册 + 能力查询 + 降级链解析
│   │   │   ├── mempool.py             # PriceSource 实现（调 openbb_mempool Fetcher）
│   │   │   ├── bgeometrics.py         # OnChainSource 实现（调 openbb_bgeometrics Fetcher + 节流）
│   │   │   └── eodhd.py               # PriceSource 实现（key 缺失时 available()=False）
│   │   ├── cache/
│   │   │   ├── __init__.py
│   │   │   ├── schema.py              # DDL + SCHEMA_VERSION + migrate()
│   │   │   └── store.py               # DuckDBStore：upsert/read/series/state/log，单连接串行化
│   │   └── i18n/
│   │       ├── __init__.py            # 词典加载 + Accept-Language 协商
│   │       ├── zh.json                # 中文词典（真源）
│   │       └── en.json                # 英文词典
│   ├── openbb_mempool/                # OpenBB provider（价格，免 key）
│   │   ├── __init__.py                # Provider 注册（ImportError 守卫）
│   │   ├── parse.py                   # 纯解析：mempool JSON → 行（不 import openbb）
│   │   └── models/
│   │       ├── __init__.py
│   │       └── crypto_historical.py   # MempoolCryptoHistoricalFetcher
│   ├── openbb_bgeometrics/            # OpenBB provider（链上，免 key，10 req/h）
│   │   ├── __init__.py                # Provider 注册（ImportError 守卫）
│   │   ├── parse.py                   # 纯解析：多序列 slug → 长表行（不 import openbb）
│   │   └── models/
│   │       ├── __init__.py
│   │       ├── _client.py             # get_json + 429 分类（对齐 eodhd 的 _client 风格）
│   │       └── onchain_series.py      # BgeometricsOnChainFetcher（批量多序列）
│   └── openbb_eodhd/                  # 复用用户适配器（vendored 或 pip 依赖，二选一，见 §8-Q6）
│       ├── __init__.py                # 追加 CryptoHistorical 注册
│       ├── eodhd_parse.py             # 追加 crypto_ohlcv_rows()
│       └── models/crypto_historical.py# EodhdCryptoHistoricalFetcher（BTC-USD.CC）
├── static/
│   ├── css/styles.css                 # 布局 + 阶段色 + 卡片 + 响应式
│   ├── js/app.js                      # 入口：加载 i18n、渲染卡片、语言切换、持久化
│   ├── js/api.js                      # fetch 封装 + 错误 toast
│   ├── js/charts.js                   # Chart.js 封装：折线 + 阈值线 + 分位带
│   ├── js/format.js                   # 数值/日期格式化（精度规则见 §7.5）
│   └── vendor/
│       ├── chart.umd.min.js
│       └── LICENSE.chartjs
├── templates/
│   ├── base.html                      # 顶栏（Logo/导航/语言切换/数据时间）+ 页脚免责声明
│   ├── index.html                     # 周期总览页（阶段卡 + 10 指标卡 + 投票明细）
│   ├── indicator.html                 # 指标详情页（曲线 + 分位 + 阈值线 + 说明）
│   └── settings.html                  # 数据源状态 + 配置指引 + 权重信息
├── tests/
│   ├── conftest.py                    # FakeSource / tmp DuckDB / 冻结 today / 样例 DataFrame
│   ├── fixtures/
│   │   ├── mempool/historical_price_usd.json
│   │   ├── bgeometrics/mvrv_zscore.json
│   │   ├── bgeometrics/sopr.json
│   │   ├── bgeometrics/...（每个 P0 链上序列一份，裁剪到 ~30 行）
│   │   ├── eodhd/btc_usd_cc_eod.json
│   │   └── weights/valid.yaml / missing_key.yaml / bad_band.yaml
│   ├── unit/
│   │   ├── test_percentile.py
│   │   ├── test_indicators_ahr999.py
│   │   ├── test_indicators_mayer.py
│   │   ├── test_indicators_ma200w.py
│   │   ├── test_stage_vote.py
│   │   ├── test_stage_aggregate.py
│   │   ├── test_weights_validation.py
│   │   └── test_parse_*.py            # 三个 provider 的纯解析
│   ├── integration/
│   │   ├── test_cache_store.py        # 幂等 upsert、断网读、同日不重复请求
│   │   ├── test_ingest_fallback.py    # 429 → stale 缓存
│   │   ├── test_api_snapshot.py       # 快照/指标/404/缺失指标 N/A
│   │   └── test_registry_extensibility.py  # US-7：注册假指标后 API 自动包含
│   └── validation/
│       └── test_historical_checkpoints.py   # P0-10 四个校验点
├── scripts/
│   ├── record_fixtures.py             # 开发期录制上游响应（默认跳过，需 --allow-network）
│   └── spike_bgeometrics.py           # 一次性确认端点/slug（T05 首日执行）
├── docs/
│   ├── architecture/2026-12-03-btc-cycle-radar-architecture.md  # 本文
│   └── indicators.md                  # 每个指标公式、口径、数据来源、已知局限
└── .github/workflows/
    ├── ci.yml                         # ruff + mypy(非阻塞) + pytest --cov + gitleaks
    └── demo.yml                       # 每日定时刷新 demo 镜像/数据
```

### 3.2 PRD 需求 → 文件追溯

| 需求 | 承载文件 |
|---|---|
| P0-01 零配置 Docker 启动 | `Dockerfile`、`docker-compose.yml`、`.dockerignore`、`src/btc_radar/main.py`、`config.py` |
| P0-02 周期总览页 | `templates/index.html`、`static/js/app.js`、`static/js/format.js`、`api/routes_api.py`（`/api/v1/snapshot`） |
| P0-03 阶段判断与证据 | `domain/stage.py`、`domain/models.py`、`templates/index.html`（`<details>` 投票表）、`api/schemas.py` |
| P0-04 指标详情页 | `templates/indicator.html`、`static/js/charts.js`、`api/routes_api.py`（`/api/v1/indicators/{id}/series`）、`api/routes_pages.py` |
| P0-05 中英双语 | `src/btc_radar/i18n/{zh,en}.json`、`static/js/app.js`、`templates/base.html` |
| P0-06 设置/数据源页 | `templates/settings.html`、`services/sources.py`、`api/routes_api.py`（`/api/v1/sources`、`/api/v1/config`） |
| P0-07 缓存与每日增量 | `cache/schema.py`、`cache/store.py`、`services/ingest.py`、`services/refresh.py` |
| P0-08 限流与降级 | `providers/throttle.py`、`providers/bgeometrics.py`、`providers/errors.py`、`services/ingest.py` |
| P0-09 权重与阈值外置 | `config/weights.yaml`、`domain/weights.py`、`api/routes_api.py`（`/api/v1/config/reload`） |
| P0-10 最小历史验证 | `tests/validation/test_historical_checkpoints.py`、`tests/fixtures/**` |
| P0-11 开源交付物 | `README.md`、`.env.example`、`.gitignore`、`LICENSE`、`NOTICE` |
| P0-12 单元测试与 CI | `tests/**`、`pyproject.toml`（`[tool.pytest.ini_options]`）、`.github/workflows/ci.yml` |
| P0-13 公开 demo | `.github/workflows/demo.yml`、`config.py`（`DEMO_MODE`）、`api/routes_api.py`（reload 在 demo 下 403） |

---

## 4. 核心数据结构与接口

### 4.1 指标注册表（US-7 的实现机制）

```python
# btc_radar/domain/models.py
from dataclasses import dataclass
from datetime import date
from typing import Literal, Protocol, Sequence
import pandas as pd

Category = Literal["valuation", "profitability", "supply", "price_tech", "sentiment"]
Unit     = Literal["ratio", "usd", "zscore", "index", "percent", "x"]
StageId  = Literal["capitulation", "accumulation", "markup", "distribution", "euphoria"]
VoteBasis = Literal["absolute", "percentile"]

@dataclass(frozen=True, slots=True)
class IndicatorSpec:
    id: str                      # 唯一 ID，snake_case，同时作为 API 路径段与 i18n 键中段
    category: Category
    unit: Unit
    precision: int               # 展示小数位（§7.5）
    primary_source: str          # "bgeometrics" | "derived" | "eodhd"
    upstream_series: str | None  # 上游序列 slug；derived 为 None
    compute: "ComputeFn | None"  # 派生指标纯函数；上游指标为 None
    requires: tuple[str, ...]    # 依赖的上游序列/指标 ID（拓扑排序用）
    min_days: int                # 出值所需最少历史天数
    vote_basis: VoteBasis
    is_primary_card: bool = True # 是否出现在总览 10 卡
    sub_series: tuple[str, ...] = ()  # 卡片内可切换的子线（如 SOPR: overall/sth/lth）

# 派生指标计算签名：输入已对齐的日频 DataFrame，输出 Series（index=date）
ComputeFn = "Callable[[pd.DataFrame, Mapping[str, float]], pd.Series]"
```

```python
# btc_radar/domain/registry.py
_REGISTRY: dict[str, IndicatorSpec] = {}

def register_indicator(spec: IndicatorSpec) -> IndicatorSpec:
    """注册（重复 ID 直接抛错，防止静默覆盖）。"""

def discover() -> None:
    """pkgutil.iter_modules(domain.indicators) 自动 import 全部模块，触发装饰器。"""

def get(indicator_id: str) -> IndicatorSpec:      # 未注册 → raise IndicatorNotFound
def all_specs() -> Sequence[IndicatorSpec]:       # 稳定排序：按 category, id
def card_specs() -> Sequence[IndicatorSpec]:      # is_primary_card=True，按注册顺序
def topological_order() -> Sequence[IndicatorSpec]:  # 按 requires 拓扑排序，供计算引擎
```

**US-7 如何被保证**：

| 层 | 是否感知具体指标 |
|---|---|
| `api/routes_api.py` | ❌ 全部走 `registry.all_specs()` / `registry.get(id)`，无硬编码 |
| `templates/index.html` | ❌ 卡片由 JS 遍历 `/api/v1/indicators` 生成 |
| `domain/stage.py` | ❌ 权重与阈值全从 `weights.yaml` 读，按 `spec.vote_basis` 分派 |
| 新增指标要做的事 | ① `domain/indicators/<id>.py` 写纯函数 + `@register_indicator`；② `i18n/*.json` 加 `indicator.<id>.*`；③ `weights.yaml` 加该指标条目 |

**验证方式（T12 的测试）**：`test_registry_extensibility.py` 在测试中动态注册一个 `dummy_indicator`，断言 `/api/v1/indicators` 与 `/api/v1/snapshot` 均自动包含它，且未修改任何 `api/` 文件。

### 4.2 Provider 抽象接口

```python
# btc_radar/providers/base.py
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal, Protocol, Mapping, Sequence, runtime_checkable
import pandas as pd

Capability = Literal["price", "onchain", "macro"]
SourceHealth = Literal["ok", "stale", "rate_limited", "unconfigured", "error"]

@dataclass(frozen=True, slots=True)
class SourceStatus:
    name: str
    capabilities: frozenset[Capability]
    requires_key: bool
    health: SourceHealth
    last_success_at: datetime | None
    last_error: str | None = None
    requests_last_hour: int = 0
    note: str | None = None          # 如 "free tier: 10 req/h, history from 2022-12-03"

@dataclass(frozen=True, slots=True)
class PriceFrame:
    symbol: str
    frame: pd.DataFrame              # index=DatetimeIndex(UTC, 日频), cols: open/high/low/close/volume
    source: str
    fetched_at: datetime
    stale: bool = False              # True = 来自缓存回退

@dataclass(frozen=True, slots=True)
class OnChainBatch:
    frame: pd.DataFrame              # index=date, columns=series_id（长转宽后的宽表，便于分位计算）
    source: str
    fetched_at: datetime
    missing: Mapping[str, str] = field(default_factory=dict)  # series_id -> 缺失原因
    stale: bool = False

@runtime_checkable
class PriceSource(Protocol):
    name: str
    capabilities: frozenset[Capability]
    requires_key: bool
    def available(self) -> bool: ...
    async def fetch_daily(self, symbol: str, start: date, end: date) -> PriceFrame: ...
    async def health(self) -> SourceStatus: ...

@runtime_checkable
class OnChainSource(Protocol):
    name: str
    capabilities: frozenset[Capability]
    requires_key: bool
    def series(self) -> Mapping[str, "SeriesMeta"]: ...
    async def fetch_series(self, series_ids: Sequence[str], start: date, end: date) -> OnChainBatch: ...
    async def health(self) -> SourceStatus: ...
```

**OpenBB 侧的落地骨架**（provider 包内，供 T04/T05 参考，形态对齐用户现有 `openbb-eodhd`）：

```python
# openbb_mempool/models/crypto_historical.py
class MempoolCryptoHistoricalFetcher(
    Fetcher[MempoolCryptoHistoricalQueryParams, list[MempoolCryptoHistoricalData]]
):
    require_credentials = False          # 免 key

    @staticmethod
    def transform_query(params: dict) -> ...: ...
    @staticmethod
    async def aextract_data(query, credentials, **kw) -> list[dict]:
        # amake_request 自定义 response_callback：先判状态码再 json()，
        # 错误翻成 "[mempool:<cls>]" 前缀的 OpenBBError（消息内不含 URL）
    @staticmethod
    def transform_data(query, data, **kw) -> list[...]:
        # 调 openbb_mempool.parse.crypto_ohlcv_rows()（纯函数，无 openbb 依赖）
```

`providers/mempool.py` 则把 Fetcher 包成 `PriceSource`：

```python
class MempoolPriceSource:                     # 满足 PriceSource Protocol
    name = "mempool"
    capabilities = frozenset({"price"})
    requires_key = False
    def available(self) -> bool: return True
    async def fetch_daily(self, symbol, start, end) -> PriceFrame:
        rows = await MempoolCryptoHistoricalFetcher.fetch_data(query)
        return PriceFrame(..., stale=False)
```

### 4.3 阶段引擎输入/输出 schema

```python
# btc_radar/domain/models.py（续）

@dataclass(frozen=True, slots=True)
class Vote:
    indicator_id: str
    value: float | None                  # 当前值；None = 缺失
    unit: Unit
    percentile: float | None             # 0..1，扩展窗口
    percentile_window_days: int
    vote: int | None                     # -2..+2；None = 缺失不投票
    vote_basis: VoteBasis
    weight: float                        # YAML 原始权重
    effective_weight: float              # 归一化后（覆盖率不足时放大）
    contribution: float                  # effective_weight * vote
    missing_reason: str | None           # "not_configured"|"insufficient_data"|"fetch_failed"

@dataclass(frozen=True, slots=True)
class StageResult:
    stage: StageId
    score: float                         # [-2, +2]
    confidence: Literal["high", "medium", "low"]
    confidence_reasons: tuple[str, ...]  # "low_coverage" | "short_window"
    coverage: float                      # 有效权重 / 总权重
    as_of: date                          # 数据日期（非当前日期）
    window_start: date
    window_end: date
    window_days: int
    votes: tuple[Vote, ...]              # 顺序 = registry 顺序，稳定
```

**计算契约（`domain/stage.py` 的三个纯函数）**：

| 函数 | 签名 | 语义 |
|---|---|---|
| `vote_for` | `(spec, value, percentile, cfg) -> int \| None` | `vote_basis=="absolute"` 走 `absolute_bands`；`=="percentile"` 走 `percentile_bands`。区间左闭右开。`value is None` → `None` |
| `aggregate` | `(votes, cfg) -> tuple[float, float]` | 剔除 `vote is None` 的项；`score = Σ(w_i*v_i) / Σ(w_i)`；返回 `(score, coverage)`。**缺失不记 0**（设计 §8.2） |
| `classify` | `(score, coverage, window_days, cfg) -> StageResult` | 按 `boundaries` 升序判定；`coverage < min_coverage` → `low`；`window_days < low_confidence_days` → `low`；`coverage < 0.8` 或 `window_days < 1095` → `medium`；否则 `high` |

### 4.4 `weights.yaml` 完整 schema

```yaml
# config/weights.yaml — schema_version 1
# 缺任何必填键 → 启动失败并报出完整路径（P0-09 ③），绝不静默用默认值
schema_version: 1

percentile:
  window: expanding          # 仅支持 expanding（P2 再开放 rolling）
  min_days: 365              # 少于此天数不计算分位
  low_confidence_days: 730   # 少于此天数 → confidence 至少降为 low

stage:
  boundaries:                # 必须严格递增，且落在 (-2, 2)
    capitulation_max: -1.2
    accumulation_max: -0.35
    markup_max: 0.35
    distribution_max: 1.2
  min_coverage: 0.60         # 有效权重覆盖率低于此值 → low
  medium_coverage: 0.80
  medium_window_days: 1095

percentile_bands:            # 默认五档（可被单指标覆盖）
  p10: -2
  p30: -1
  p70: 0
  p90: 1
  # 其余归 +2（> p90）

indicators:
  mvrv_z:
    weight: 0.15
    vote_basis: absolute
    absolute_bands:          # 顺序无关，按 gte/lt 匹配；必须无重叠、无空洞
      - {vote: -2, lt: 0}
      - {vote: -1, gte: 0, lt: 1}
      - {vote: 0,  gte: 1, lt: 2}
      - {vote: 1,  gte: 2, lt: 3}
      - {vote: 2,  gte: 3}
  puell:
    weight: 0.12
    vote_basis: absolute
    absolute_bands:
      - {vote: -2, lt: 0.5}
      - {vote: -1, gte: 0.5, lt: 1}
      - {vote: 0,  gte: 1, lt: 2}
      - {vote: 1,  gte: 2, lt: 3}
      - {vote: 2,  gte: 3}
  sopr:
    weight: 0.12
    vote_basis: absolute
    absolute_bands:
      - {vote: -2, lt: 0.95}
      - {vote: -1, gte: 0.95, lt: 1.0}
      - {vote: 0,  gte: 1.0, lt: 1.05}   # 注意：设计文档写 "≈1.0"，此处明确为 [1.0, 1.05)
      - {vote: 1,  gte: 1.05, lt: 1.10}
      - {vote: 2,  gte: 1.10}
  ahr999:
    weight: 0.12
    vote_basis: absolute
    absolute_bands:
      - {vote: -2, lt: 0.45}
      - {vote: -1, gte: 0.45, lt: 0.8}
      - {vote: 0,  gte: 0.8, lt: 1.2}
      - {vote: 1,  gte: 1.2, lt: 2}
      - {vote: 2,  gte: 2}
  mayer:
    weight: 0.10
    vote_basis: absolute
    absolute_bands:
      - {vote: -2, lt: 0.8}
      - {vote: -1, gte: 0.8, lt: 1.0}
      - {vote: 0,  gte: 1.0, lt: 1.5}
      - {vote: 1,  gte: 1.5, lt: 2.4}
      - {vote: 2,  gte: 2.4}
  nupl:
    weight: 0.10
    vote_basis: percentile
  mvrv_ratio:
    weight: 0.08
    vote_basis: percentile
  realized_price:
    weight: 0.07
    vote_basis: percentile
  sth_lth_rp:
    weight: 0.07
    vote_basis: percentile
  ma200w:
    weight: 0.07
    vote_basis: percentile
```

> 权重合计 = 1.00（`mvrv_z .15 + puell .12 + sopr .12 + ahr999 .12 + mayer .10 + nupl .10 + mvrv_ratio .08 + realized_price .07 + sth_lth_rp .07 + ma200w .07`）。加载时校验：① 和为 1.0（±1e-6）；② `indicators` 的键集合 == 注册表 `card_specs()` 的 ID 集合（多/少都报错）；③ `absolute_bands` 无重叠无空洞；④ `boundaries` 严格递增。

### 4.5 API 端点清单

统一约定：
- 前缀 `/api/v1`；成功 = `{"data": ..., "meta": {...}}`；失败 = 对应 4xx/5xx + `{"error": {"type","message","detail"}, "meta": {...}}`。
- `meta` 固定含 `as_of`（数据日期）、`generated_at`（UTC 时间戳）、`stale`（bool）、`i18n_lang_hint`（可选）。
- 指标路径段走注册表白名单校验，非法 → 404（防注入，PRD §7.4）。

| # | 方法 | 路径 | 用途 | 关键参数 |
|---|---|---|---|---|
| 1 | GET | `/` | 总览页 HTML | `?lang=zh\|en` |
| 2 | GET | `/indicator/{indicator_id}` | 详情页 HTML | `?range=1y\|3y\|all` |
| 3 | GET | `/settings` | 设置页 HTML | — |
| 4 | GET | `/healthz` | 存活探针 | — |
| 5 | GET | `/api/v1/indicators` | 指标注册表元数据（前端据此生成卡片） | — |
| 6 | GET | `/api/v1/indicators/{id}` | 单指标元数据 + 当前状态 | — |
| 7 | GET | `/api/v1/indicators/{id}/series` | 单指标时间序列 | `range`, `sub` |
| 8 | GET | `/api/v1/snapshot` | 总览快照（阶段 + 10 卡 + 投票） | — |
| 9 | GET | `/api/v1/stage` | 阶段详情（等价于 snapshot.stage 展开） | — |
| 10 | GET | `/api/v1/sources` | 数据源状态列表 | — |
| 11 | GET | `/api/v1/config` | 生效配置摘要 | — |
| 12 | POST | `/api/v1/config/reload` | 重载 weights.yaml（demo 下 403） | — |
| 13 | GET | `/api/v1/i18n/{lang}` | 词典（可被静态文件替代，保留以支持自定义部署） | `lang ∈ {zh,en}` |

**示例 1 — `GET /api/v1/snapshot`**

```json
{
  "data": {
    "stage": {
      "id": "distribution",
      "score": 0.62,
      "confidence": "medium",
      "confidence_reasons": ["coverage_below_0_8"],
      "coverage": 0.90,
      "window": {"start": "2022-12-03", "end": "2026-12-02", "days": 1461},
      "as_of": "2026-12-02"
    },
    "cards": [
      {
        "id": "mvrv_z",
        "category": "valuation",
        "unit": "zscore",
        "precision": 2,
        "value": 2.41,
        "percentile": 0.87,
        "percentile_window_days": 1461,
        "vote": 2,
        "signal": "overvalued",
        "weight": 0.15,
        "effective_weight": 0.15,
        "contribution": 0.30,
        "as_of": "2026-12-02",
        "stale": false,
        "missing_reason": null,
        "sub_series": []
      },
      {
        "id": "sopr",
        "category": "profitability",
        "unit": "ratio",
        "precision": 2,
        "value": 1.02,
        "percentile": 0.55,
        "vote": 0,
        "signal": "neutral",
        "as_of": "2026-12-02",
        "stale": true,
        "missing_reason": null,
        "sub_series": ["overall", "sth", "lth"],
        "sub_values": {"overall": 1.02, "sth": 1.001, "lth": 1.07}
      },
      {
        "id": "sth_lth_rp",
        "category": "supply",
        "unit": "ratio",
        "precision": 2,
        "value": null,
        "percentile": null,
        "vote": null,
        "signal": "unknown",
        "as_of": null,
        "stale": false,
        "missing_reason": "fetch_failed",
        "sub_series": ["sth_rp", "lth_rp"]
      }
    ],
    "sources_summary": {"ok": 2, "stale": 1, "unconfigured": 1, "error": 0}
  },
  "meta": {
    "as_of": "2026-12-02",
    "generated_at": "2026-12-03T00:20:11Z",
    "stale": true,
    "config": {"weights_path": "config/weights.yaml", "indicator_count": 10, "schema_version": 1}
  }
}
```

**示例 2 — `GET /api/v1/indicators/mvrv_z/series?range=1y`**

```json
{
  "data": {
    "id": "mvrv_z",
    "unit": "zscore",
    "precision": 2,
    "range": "1y",
    "window": {"start": "2025-12-02", "end": "2026-12-02", "days": 366},
    "source": "bgeometrics",
    "thresholds": {
      "bands": [
        {"vote": -2, "lt": 0},
        {"vote": -1, "gte": 0, "lt": 1},
        {"vote": 0, "gte": 1, "lt": 2},
        {"vote": 1, "gte": 2, "lt": 3},
        {"vote": 2, "gte": 3}
      ]
    },
    "percentile_band": null,
    "points": [
      {"d": "2025-12-02", "v": 2.11},
      {"d": "2025-12-03", "v": 2.14}
    ]
  },
  "meta": {"as_of": "2026-12-02", "generated_at": "2026-12-03T00:20:12Z", "stale": false}
}
```

**示例 3 — `GET /api/v1/sources`**

```json
{
  "data": [
    {"name": "mempool", "capabilities": ["price"], "requires_key": false,
     "health": "ok", "last_success_at": "2026-12-03T00:19:58Z",
     "requests_last_hour": 1, "note": "free, history from 2018"},
    {"name": "bgeometrics", "capabilities": ["onchain"], "requires_key": false,
     "health": "stale", "last_success_at": "2026-12-02T00:04:31Z",
     "requests_last_hour": 3, "note": "free tier 10 req/h, history from 2022-12-03"},
    {"name": "eodhd", "capabilities": ["price", "macro"], "requires_key": true,
     "health": "unconfigured", "last_success_at": null,
     "requests_last_hour": 0, "note": "optional enhancement"}
  ],
  "meta": {"as_of": "2026-12-02", "generated_at": "2026-12-03T00:20:12Z", "stale": false}
}
```

**错误体示例（未知指标）**

```json
{"error": {"type": "IndicatorNotFound", "message": "unknown indicator: foo_bar", "detail": {"available": ["mvrv_z", "puell", "..."]}},
 "meta": {"generated_at": "2026-12-03T00:20:12Z"}}
```

### 4.6 DuckDB schema

**决策：价格用宽表（一行一天一资产），指标用长表（tidy）。**

- 价格天然是「同一主键多列」（OHLCV），宽表读写都简单。
- 指标是「无限增列」的维度，长表让**新增指标零 DDL 迁移**（US-7 的存储侧保证），也让「按指标查全历史」是单索引扫描。

```sql
-- btc_radar/cache/schema.py  SCHEMA_VERSION = 1
CREATE TABLE IF NOT EXISTS schema_meta (
    key   VARCHAR PRIMARY KEY,
    value VARCHAR NOT NULL
);  -- 存 schema_version / created_at / last_ingest_date

CREATE TABLE IF NOT EXISTS price_daily (
    symbol     VARCHAR NOT NULL,     -- 统一大写，如 'BTC-USD'
    date       DATE    NOT NULL,     -- UTC 自然日
    open       DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
    volume     DOUBLE,
    source     VARCHAR NOT NULL,     -- 'mempool' | 'eodhd'
    fetched_at TIMESTAMP NOT NULL,   -- UTC
    PRIMARY KEY (symbol, date)
);

CREATE TABLE IF NOT EXISTS indicator_series (
    indicator_id VARCHAR NOT NULL,   -- registry 的 id；derived 指标也用同一张表
    date         DATE    NOT NULL,
    value        DOUBLE,
    source       VARCHAR NOT NULL,   -- 'bgeometrics' | 'derived'
    is_derived   BOOLEAN NOT NULL DEFAULT FALSE,
    fetched_at   TIMESTAMP NOT NULL,
    PRIMARY KEY (indicator_id, date)
);
CREATE INDEX IF NOT EXISTS idx_indicator_date ON indicator_series (indicator_id, date DESC);

CREATE TABLE IF NOT EXISTS source_state (
    source             VARCHAR PRIMARY KEY,
    health             VARCHAR NOT NULL,   -- ok|stale|rate_limited|unconfigured|error
    last_success_at    TIMESTAMP,
    last_attempt_at    TIMESTAMP,
    last_error         VARCHAR,
    requests_last_hour INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS fetch_log (
    ts          TIMESTAMP NOT NULL,
    source      VARCHAR   NOT NULL,
    endpoint    VARCHAR   NOT NULL,
    status_code INTEGER,
    latency_ms  INTEGER,
    cache_hit   BOOLEAN   NOT NULL DEFAULT FALSE,
    rows        INTEGER,
    error       VARCHAR
);
```

**并发约束（必须写进 README 与 Dockerfile）**：DuckDB 单进程写。因此 uvicorn 固定 `--workers 1`，后台刷新用进程内 `asyncio.create_task`，所有写操作经 `DuckDBStore` 内的 `asyncio.Lock` 串行化。若未来要多 worker，需切 Postgres（明确列为非目标）。

---

## 5. 关键流程时序

### 5.1 冷启动：首次拉数并落 DuckDB（P0-01 / P0-07）

```mermaid
sequenceDiagram
    autonumber
    participant U as 浏览器
    participant A as FastAPI (api/app.py)
    participant L as lifespan (main.py)
    participant I as services/ingest.py
    participant R as providers/registry.py
    participant M as providers/mempool.py
    participant B as providers/bgeometrics.py
    participant S as cache/store.py
    participant D as DuckDB

    A->>L: startup
    L->>S: open() + migrate()
    S->>D: CREATE TABLE IF NOT EXISTS ...
    L->>S: get_meta("last_ingest_date")
    alt last_ingest_date == today
        L-->>A: 跳过拉数（幂等，P0-07 ③）
    else 需要拉数
        L->>I: run_ingest(force=False)
        I->>R: price_chain() → [mempool, eodhd]
        I->>M: fetch_daily("BTC-USD", 2018-01-01, today)
        M->>M: MempoolCryptoHistoricalFetcher.fetch_data()
        M-->>I: PriceFrame(rows≈3000, stale=False)
        I->>S: upsert_price(frame)  (幂等 UPSERT)
        S->>D: INSERT ... ON CONFLICT DO UPDATE
        I->>R: onchain_sources() → [bgeometrics]
        loop 每个 P0 链上序列（≤9，批量端点优先）
            I->>B: fetch_series([ids], start=2022-12-03, end=today)
            B->>B: TokenBucket.acquire()  (10/h)
            alt 200
                B-->>I: OnChainBatch
                I->>S: upsert_indicator(batch)
            else 429
                B->>B: 指数退避 3 次（1s/2s/4s）
                B-->>I: raise SourceRateLimited
                I->>S: read_indicator_cache(ids)
                S-->>I: 旧数据（stale=True）
            end
        end
        I->>S: set_meta("last_ingest_date", today)
        L-->>A: 就绪（部分失败不阻塞启动）
    end
    U->>A: GET /
    A->>I: build_snapshot()
    I-->>A: Snapshot(stale 标记按源)
    A-->>U: 200 HTML（含"数据时间"）
```

**关键点**：拉数在 `lifespan` 中执行但**不阻塞就绪判定超过 90 s**——超过则先放行（页面显示 N/A + "数据拉取中"），后台任务继续。这是 P0-01（30 s 可访问）与 PRD §7.1（90 s 冷启动完成）之间的调和：**页面可访问 ≠ 数据齐备**。

### 5.2 缓存命中：渲染总览页（P0-02 / §7.1 P95<300ms）

```mermaid
sequenceDiagram
    autonumber
    participant U as 浏览器
    participant P as routes_pages.py
    participant T as Jinja2 (templates/base.html)
    participant A as routes_api.py
    participant S as services/snapshot.py
    participant ST as cache/store.py
    participant D as DuckDB
    participant J as static/js/app.js
    participant C as Chart.js

    U->>P: GET / (Cookie: lang=zh)
    P->>T: render("index.html", lang, weights_meta)
    T-->>U: 200 HTML 骨架（<100 KB，无数据）
    U->>J: 执行 app.js
    J->>A: GET /api/v1/indicators  （并行）
    J->>A: GET /api/v1/snapshot     （并行）
    A->>S: build_snapshot()
    S->>ST: read_price("BTC-USD", start)
    ST->>D: SELECT ... FROM price_daily
    S->>ST: read_indicator(ids, start)
    ST->>D: SELECT ... FROM indicator_series WHERE indicator_id IN (...)
    S->>S: 派生指标（ahr999/mayer/ma200w）纯函数计算
    S->>S: percentile.expanding() → vote_for() → aggregate() → classify()
    S-->>A: Snapshot（无网络 I/O）
    A-->>J: 200 JSON（P95 < 300 ms）
    J->>J: 渲染 10 张卡片（按 /indicators 元数据）
    J->>U: 首屏可交互（P95 < 2 s）
    U->>J: 点击卡片
    J->>C: 懒加载 charts.js → GET /series → new Chart()
```

### 5.3 429 降级：返回缓存并标注（P0-08 / US-9）

```mermaid
sequenceDiagram
    autonumber
    participant SCH as services/refresh.py
    participant I as services/ingest.py
    participant B as providers/bgeometrics.py
    participant TB as providers/throttle.py
    participant UP as BGeometrics API
    participant ST as cache/store.py
    participant A as routes_api.py
    participant U as 浏览器

    SCH->>SCH: 距上次成功 > 24h → 触发后台刷新
    SCH->>I: run_ingest(force=False)
    I->>B: fetch_series(["mvrv_z","sopr",...])
    B->>TB: acquire(1)
    alt 本小时已用 10 次
        TB-->>B: raise SourceRateLimited("budget_exhausted")
        B-->>I: SourceRateLimited
    else 有配额
        TB-->>B: ok
        B->>UP: GET /v1/... 
        UP-->>B: 429 Too Many Requests
        B->>TB: backoff(1s) → retry ×3
        B->>UP: retry → 429
        B-->>I: SourceRateLimited(retry_after=?)
    end
    I->>ST: read_indicator_cache(ids, fallback_any_age=True)
    ST-->>I: 2026-12-02 的数据（stale）
    I->>ST: update_source_state("bgeometrics", health="stale", last_error="429")
    I-->>SCH: IngestReport(partial=True, stale_ids=[...])
    Note over I: 不抛 5xx（P0-08 ①）
    U->>A: GET /api/v1/snapshot
    A-->>U: 200 + meta.stale=true + 卡片 stale=true
    U->>U: 顶栏显示「缓存数据 · 更新于 2026-12-02」
```

**降级矩阵（完整）**

| 场景 | 价格链行为 | 链上行为 | 前端表现 | HTTP |
|---|---|---|---|---|
| 全部正常 | mempool 成功 | bgeometrics 成功 | 正常 | 200 |
| mempool 失败 + 有 EODHD key | 切 eodhd | — | 顶栏「价格源: EODHD」 | 200 |
| mempool 失败 + 无 key + 有缓存 | 用缓存 | — | 价格类卡片 `stale`，其余正常 | 200 |
| bgeometrics 429 + 有缓存 | — | 用缓存 | 「缓存数据 · 更新于 X」 | 200 |
| bgeometrics 429 + 无缓存 | — | 该指标 `missing_reason=fetch_failed` | 卡片 `N/A · 拉取失败` | 200 |
| 全部失败 + 无任何缓存 | — | — | 空态引导 + 数据源状态链接 | 200（页面）/ 503（`/api/v1/snapshot` 的 `data.stage=null`） |
| demo 模式调用 reload | — | — | toast「Demo 只读」 | 403 |

---

## 6. 任务列表（13 个，按实现顺序）

> 粒度原则：一个任务 = 一个可独立验收的模块边界；任务内文件 ≥3 个（T09 例外：逻辑密度高）。

| ID | 标题 | 涉及文件 | 依赖 | 验收标准 |
|---|---|---|---|---|
| **T01** | 项目骨架、配置与容器化 | `pyproject.toml`、`uv.lock`、`.python-version`、`.env.example`、`.gitignore`、`.dockerignore`、`LICENSE`、`NOTICE`、`Dockerfile`、`docker-compose.yml`、`src/btc_radar/{__init__,main,config,logging,constants}.py` | — | ① `uv sync` 成功；② `uv run python -c "import btc_radar"` < 800 ms；③ `docker compose up -d` 后 30 s 内 `GET /healthz` 200 且无 ERROR 日志；④ `Settings` 从 `.env` 读到 4 个键，缺 `EODHD_API_KEY` 不报错（可选）；⑤ 日志为单行 JSON，含 §7.3 全部字段 |
| **T02** | DuckDB 缓存层 | `cache/__init__.py`、`cache/schema.py`、`cache/store.py`、`tests/integration/test_cache_store.py` | T01 | ① `migrate()` 幂等（跑两次无副作用），`schema_version` 写入 `schema_meta`；② `upsert_price` / `upsert_indicator` 重复执行不产生重复行且 `fetched_at` 更新；③ `read_price(symbol,start)` 返回按 date 升序 DataFrame；④ 进程重启后数据仍在（文件持久化）；⑤ 写入经 `asyncio.Lock` 串行化，10 并发写无异常 |
| **T03** | Provider 契约、错误与节流 | `providers/{__init__,base,errors,throttle,registry}.py`、`tests/unit/test_throttle.py` | T01 | ① `PriceSource` / `OnChainSource` 为 `runtime_checkable` Protocol，`isinstance(fake, PriceSource)` 为 True；② `TokenBucket(limit=10, per=3600)` 第 11 次 `acquire` 立即抛 `SourceRateLimited`（注入假时钟，不 sleep）；③ 退避序列为 1/2/4 s 且最多 3 次；④ 错误类继承树 `SourceError → {Unavailable, RateLimited, AuthError, SchemaError}`；⑤ `registry.resolve_price_chain()` 在无 key 时返回 `["mempool"]`，有 key 时返回 `["mempool","eodhd"]` |
| **T04** | mempool 价格 provider（OpenBB） | `src/openbb_mempool/{__init__,parse}.py`、`src/openbb_mempool/models/{__init__,crypto_historical}.py`、`src/btc_radar/providers/mempool.py`、`tests/unit/test_parse_mempool.py`、`tests/fixtures/mempool/historical_price_usd.json` | T01,T03 | ① `parse.crypto_ohlcv_rows(fixture)` 输出行数正确、字段 `date/open/high/low/close/volume` 齐备、无 openbb import；② 时间戳按 UTC 归日为 `date`；③ `MempoolPriceSource.fetch_daily` 返回 `PriceFrame` 且 `frame.index` 为升序 DatetimeIndex；④ 上游 5xx → `SourceUnavailable`（消息不含 URL）；⑤ `openbb_mempool.mempool_provider` 可在装有 openbb-core 时被 `Provider` 构造（单测仅断言对象非 None） |
| **T05** | BGeometrics 链上 provider（OpenBB，含 10 req/h 节流） | `src/openbb_bgeometrics/{__init__,parse}.py`、`src/openbb_bgeometrics/models/{__init__,_client,onchain_series}.py`、`src/btc_radar/providers/bgeometrics.py`、`scripts/spike_bgeometrics.py`、`tests/unit/test_parse_bgeometrics.py`、`tests/fixtures/bgeometrics/*.json` | T01,T03 | ① **首个动作**：跑 `scripts/spike_bgeometrics.py` 用 ≤3 次真实请求确认每个 P0 序列的端点与 slug，把结果写入 `docs/indicators.md`；② `parse` 对缺失字段/null 容错，返回长表行 `(series_id, date, value)`；③ 一次调用批量取多序列（≤10 个），`fetch_series` 返回宽表 `OnChainBatch`；④ 单次 `run_ingest` 对 BGeometrics 的请求数 ≤ 10（`fetch_log` 计数断言）；⑤ 429 → 退避 3 次后 `SourceRateLimited` |
| **T06** | EODHD 增强（可选，需 key） | `src/openbb_eodhd/{__init__,eodhd_parse}.py`（追加 `crypto_ohlcv_rows` + `CryptoHistorical` 注册）、`src/openbb_eodhd/models/crypto_historical.py`、`src/btc_radar/providers/eodhd.py`、`tests/unit/test_parse_eodhd_crypto.py`、`tests/fixtures/eodhd/btc_usd_cc_eod.json` | T03,T04 | ① 无 `EODHD_API_KEY` 时 `EodhdPriceSource.available()` 为 False，且不进降级链；② `BTC-USD.CC` 解析出 OHLCV，字段口径与 mempool 一致（同为 UTC 日频）；③ 403/402/429 分别映射 `AuthError`/`RateLimited`/`RateLimited`（复用现有 `classify_status`）；④ 不破坏原有 8 个模型（现有 tests 全绿） |
| **T07** | 采集编排：降级链 + 幂等增量 | `services/{__init__,ingest,refresh}.py`、`tests/integration/test_ingest_fallback.py` | T02,T04,T05,T06 | ① `run_ingest` 在同一天第二次调用时**零上游请求**（`fetch_log` 行数不变）；② mempool 抛 `SourceUnavailable` 且存在 key → 自动切 eodhd；③ 单序列失败不影响其他序列落库（故障隔离）；④ 429 场景下 `run_ingest` 正常返回 `IngestReport(partial=True)`，不抛异常；⑤ `refresh.should_refresh(now)` 在 `last_success_at` < 24h 时返回 False |
| **T08** | 领域层：指标注册表 + 三个派生指标 | `domain/{__init__,models,registry,percentile}.py`、`domain/indicators/{__init__,_common,ahr999,mayer,ma200w}.py`、`tests/unit/test_percentile.py`、`tests/unit/test_indicators_*.py` | T01 | ① `discover()` 后 `registry.all_specs()` 含 10 个 P0 指标；② AHR999 在已知输入上等于手算值（±1e-9）；③ Mayer = close / SMA200，前 199 天为 NaN；④ 200W MA 前 1399 天为 NaN，第 1400 天起有值；⑤ `percentile.expanding()` 在 <365 天返回 None，≥365 天返回 [0,1] 且与 `scipy`-free 手算一致；⑥ 领域层 `grep -r "import openbb\|import duckdb\|import httpx"` 为空 |
| **T09** | 领域层：权重配置 + 阶段引擎 | `domain/{weights,stage}.py`、`config/weights.yaml`、`tests/unit/{test_weights_validation,test_stage_vote,test_stage_aggregate}.py` | T08 | ① `load_weights("config/weights.yaml")` 成功且权重和为 1.0；② 删除 `indicators.mvrv_z.weight` → `ConfigInvalid` 消息含完整路径 `indicators.mvrv_z.weight`（P0-09 ③）；③ `absolute_bands` 重叠/有空洞 → `ConfigInvalid`；④ 改 `mvrv_z.weight` 0.15→0.30 后 `score` 变化（单测断言）；⑤ 缺失 2/10 指标时 `score` 按剩余权重归一化（不记 0）；⑥ `coverage=0.5` → `confidence=low` 且 `reasons=["low_coverage"]` |
| **T10** | 快照服务 + API 层 | `services/snapshot.py`、`services/sources.py`、`api/{__init__,app,deps,routes_api,routes_pages,schemas,errors}.py`、`tests/integration/test_api_snapshot.py` | T02,T07,T09 | ① `GET /api/v1/snapshot` 返回 10 卡 + stage，P95 < 300 ms（缓存命中，100 次压测）；② `GET /api/v1/indicators` 返回注册表元数据；③ 未知 id → 404 + `IndicatorNotFound`；④ 缺失指标卡片 `value=null` + `missing_reason` 非空；⑤ `POST /api/v1/config/reload` 在 `DEMO_MODE=1` 下 403；⑥ 所有异常映射见 `api/errors.py` 表，无裸 500（测试断言每种异常对应状态码） |
| **T11** | 前端页面、图表与 i18n | `templates/{base,index,indicator,settings}.html`、`static/css/styles.css`、`static/js/{app,api,charts,format}.js`、`static/vendor/{chart.umd.min.js,LICENSE.chartjs}`、`src/btc_radar/i18n/{__init__,zh,en}.json`、`api/routes_api.py`（i18n 端点） | T10 | ① 1440×900 一屏可见阶段标签 + 10 卡（截图比对）；② 中/英切换即时生效且刷新后保持（`localStorage` + `lang` cookie）；③ 任一语言下 DOM 中不含 `indicator.` 前缀的裸 key（断言 `document.body.innerText` 不含 `[a-z]+\\.[a-z_]+\\.[a-z_]+` 形式的 key）；④ 详情页 1Y/3Y/全部切换正常，数据不足按钮置灰；⑤ 首屏 JS+CSS < 500 KB（gzip 前）；⑥ 断网（停掉网络）后总览页仍 200 并显示上次数据 |
| **T12** | 测试体系、fixture 与历史校验 | `tests/conftest.py`、`tests/fixtures/**`、`tests/validation/test_historical_checkpoints.py`、`tests/integration/test_registry_extensibility.py`、`scripts/record_fixtures.py`、`pyproject.toml`（pytest/cov 配置） | T02–T11 | ① `pytest -p no:cacheprovider` 在**断网 + 无 key** 下 100% 通过；② 领域层覆盖率 ≥ 80%（`pytest --cov=btc_radar.domain`）；③ 校验点：2022-11-21 → `capitulation`/`accumulation`；2024-03-14 → `markup`/`distribution`；2018-12-15 → 价格类指标 vote ≤ -1；2021-11-10 → 价格类指标 vote ≥ +1；④ 失败时打印「期望 vs 实际」；⑤ `test_registry_extensibility` 证明新增指标不改 `api/` 代码 |
| **T13** | CI、文档与公开 demo | `.github/workflows/{ci,demo}.yml`、`README.md`、`docs/indicators.md`、`config.py`（`DEMO_MODE` 只读约束） | T12 | ① CI 在 PR 上跑 ruff + pytest + gitleaks，全绿；② 全仓库 `grep -rE "(api[_-]?key|token)\\s*=\\s*['\\\"][A-Za-z0-9]{16,}"` 无命中；③ README 含 3 步启动、架构图、10 指标公式表、新增指标/Provider 步骤、免责声明（中英）；④ demo 工作流每日刷新，`DEMO_MODE=1` 下 reload 403、设置页隐藏按钮；⑤ `LICENSE` 为 AGPL-3.0 全文，`NOTICE` 列全上游 |

### 6.1 任务依赖图

```mermaid
graph TD
    T01[T01 骨架/配置/容器] --> T02[T02 DuckDB 缓存层]
    T01 --> T03[T03 Provider 契约/错误/节流]
    T01 --> T08[T08 注册表+派生指标]
    T03 --> T04[T04 mempool provider]
    T03 --> T05[T05 bgeometrics provider]
    T04 --> T06[T06 EODHD 增强]
    T02 --> T07[T07 采集编排]
    T04 --> T07
    T05 --> T07
    T06 --> T07
    T08 --> T09[T09 权重+阶段引擎]
    T02 --> T10[T10 快照服务+API]
    T07 --> T10
    T09 --> T10
    T10 --> T11[T11 前端+图表+i18n]
    T11 --> T12[T12 测试/fixture/历史校验]
    T12 --> T13[T13 CI/文档/demo]

    style T01 fill:#e8f4ff
    style T09 fill:#fff4e6
    style T12 fill:#f0ffe8
```

**并行建议**：`T02` / `T03` / `T08` 三条支线可在 T01 后并行（分别给 3 个工程师）；`T04` / `T05` 并行；`T06` 可与 `T07` 并行。关键路径为 `T01 → T03 → T05 → T07 → T10 → T11 → T12 → T13`。

---

## 7. 共享知识（跨文件约定）

### 7.1 命名规范

| 对象 | 规范 | 示例 |
|---|---|---|
| 指标 ID | `snake_case`，全局唯一，同时作为 API 路径段 | `mvrv_z`、`sth_lth_rp`、`ma200w` |
| 上游序列 slug | `snake_case`，与指标 ID 不同名时以 `<indicator>_<sub>` | `sopr_sth`、`sth_rp` |
| Python 模块/函数/变量 | `snake_case`；类 `PascalCase`；常量 `UPPER_SNAKE` | `build_snapshot`、`PriceFrame`、`SCHEMA_VERSION` |
| API 路径 | 全小写，资源复数，版本前缀 | `/api/v1/indicators/{id}/series` |
| 阶段 ID | 固定五值 | `capitulation`/`accumulation`/`markup`/`distribution`/`euphoria` |
| 信号枚举 | `undervalued`/`neutral`/`overvalued`/`unknown` | 由 `vote` 派生：≤-1 → undervalued，0 → neutral，≥1 → overvalued |
| DB 表/列 | `snake_case`，表名单数 | `price_daily`、`indicator_series` |
| CSS 类 | BEM 风格 `block__element--modifier` | `card__value--stale` |
| i18n key | 见 §7.4 | `stage.capitulation.name` |

### 7.2 错误类型（统一分类）

```python
# btc_radar/providers/errors.py
class SourceError(Exception): ...            # 基类，带 source: str
class SourceUnavailable(SourceError): ...    # 网络/5xx/超时
class SourceRateLimited(SourceError): ...    # 429/配额耗尽，带 retry_after: int | None
class SourceAuthError(SourceError): ...      # 401/403/key 无效
class SourceSchemaError(SourceError): ...    # 上游字段变更/解析失败

# btc_radar/domain/errors.py（领域）
class DomainError(Exception): ...
class IndicatorNotFound(DomainError): ...
class ConfigInvalid(DomainError): ...        # 带 errors: list[str]，每条含 YAML 路径
class InsufficientData(DomainError): ...     # 天数不足
```

| 异常 | HTTP | `error.type` | 前端表现 |
|---|---|---|---|
| `IndicatorNotFound` | 404 | `IndicatorNotFound` | 详情页可读提示 + 返回总览 |
| `ConfigInvalid` | 500（启动期则进程退出） | `ConfigInvalid` | toast 显示具体缺失键 |
| `InsufficientData` | 200（该指标 `missing_reason=insufficient_data`） | — | 卡片 `N/A · 数据不足` |
| `SourceUnavailable` / `RateLimited` / `AuthError` / `SchemaError` | **不外抛**（内部降级） | — | 卡片 `stale` 或 `N/A` + 数据源状态页可查 |
| 无缓存且全部源失败 | 503（仅 `/api/v1/snapshot`） | `NoDataAvailable` | 空态引导文案 |

> **硬规则**：上游 429 永不以 429 传给浏览器（P0-08 ①）。`api/errors.py` 的映射表是唯一真源，禁止在路由内手写 `HTTPException` 状态码。

### 7.3 日志字段（JSON 单行）

```json
{"ts":"2026-12-03T00:19:58.412Z","level":"INFO","logger":"btc_radar.providers.mempool",
 "event":"upstream_request","source":"mempool","endpoint":"/api/v1/historical-price",
 "status_code":200,"latency_ms":842,"cache_hit":false,"rows":3012,
 "indicator_id":null,"request_id":"01J...","error":null}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `ts` / `level` / `logger` | ✅ | ISO 8601 UTC 毫秒；`logger` 为模块 `__name__` |
| `event` | ✅ | 枚举：`upstream_request`/`cache_read`/`cache_write`/`ingest_start`/`ingest_end`/`stage_computed`/`config_reload`/`request` |
| `source` / `endpoint` | 上游相关 | `source` ∈ {mempool,bgeometrics,eodhd} |
| `status_code` / `latency_ms` / `rows` | 上游相关 | `rows` = 落库行数 |
| `cache_hit` | ✅（I/O 事件） | 布尔 |
| `indicator_id` | 指标相关 | — |
| `request_id` | ✅ | 每请求生成，透传到下游 |
| `error` | 失败时 | **只放异常类名 + 短码**，绝不放 URL/响应正文（脱敏，PRD §7.4） |

### 7.4 i18n key 规范

```
<namespace>.<entity>.<field>[.<sub>]
```

| namespace | 用途 | 示例 |
|---|---|---|
| `app` | 全局/顶栏/页脚 | `app.title`、`app.nav.overview`、`app.footer.disclaimer` |
| `stage` | 阶段名与解读 | `stage.capitulation.name`、`stage.capitulation.hint` |
| `indicator` | 指标文案 | `indicator.mvrv_z.name`、`indicator.mvrv_z.short`、`indicator.mvrv_z.desc`、`indicator.mvrv_z.formula`、`indicator.mvrv_z.unit` |
| `category` | 指标分类 | `category.valuation` |
| `signal` | 方向标签 | `signal.undervalued`、`signal.neutral`、`signal.overvalued`、`signal.unknown` |
| `settings` | 设置页 | `settings.sources.status.ok`、`settings.sources.requires_key` |
| `common` | 通用 | `common.na`、`common.loading`、`common.retry`、`common.data_time` |
| `reason` | 缺失/降级原因 | `reason.not_configured`、`reason.insufficient_data`、`reason.fetch_failed`、`reason.low_coverage`、`reason.short_window` |
| `error` | 错误提示 | `error.indicator_not_found` |

规则：
1. `zh.json` 是**真源**；`en.json` 缺失键 → 回退 `zh` → 若 `zh` 也缺 → 返回空串 + `console.warn`（**绝不显示 key 原文**，P0-05 ③）。
2. 全部 key 扁平化（`{"stage.capitulation.name": "深度底部"}`），避免嵌套取值路径。
3. 前端启动时断言：`zh` 与 `en` 的键集合差异仅允许 `en` 少键（CI 加一条测试）。

### 7.5 时间、时区与数值精度

| 项 | 约定 |
|---|---|
| 时间基准 | 一切以 **UTC 自然日** 为准；上游带时区的时间戳先转 UTC 再取 `date` |
| 存储类型 | DuckDB `DATE`（日频）/ `TIMESTAMP`（`fetched_at`，UTC，无时区偏移） |
| API 序列化 | 日期 `YYYY-MM-DD`；时间戳 `YYYY-MM-DDTHH:MM:SSZ`（带 `Z`） |
| 展示 | 不换算用户本地时区（避免「昨天的数据今天变」的歧义）；顶栏「数据时间」= `meta.as_of` |
| 「今天」 | 通过依赖注入 `today: date`（默认 `datetime.now(timezone.utc).date()`），测试可覆盖 |
| 分位窗口 | 扩展窗口：`[series_start, as_of]`，最少 365 天 |
| 数值存储 | `DOUBLE`（float64）。分析型展示场景，不用 Decimal；文档注明「不用于清算/记账」 |
| 展示精度 | 比值类 2 位；USD ≥1000 千分位 + 0 位；USD <1000 两位；百分比 0 位；z-score 2 位；AHR999 2 位 |
| 缺失 | `null`（JSON）/ `NULL`（DB）。**禁止**用 0 或 `-1` 哨兵值 |
| 阶段分界比较 | 左闭右开：`score <= capitulation_max` → capitulation；`< x <= y` 逐段 |

### 7.6 其他跨文件约定

- **领域层禁 import 清单**：`openbb_core`、`duckdb`、`httpx`、`aiohttp`、`fastapi`。CI 加 `grep` 断言。
- **`parse.py` 禁 import 清单**：`openbb_core`（沿用用户 `eodhd_parse.py` 的既有约定，保证测试可脱离 openbb 加载）。
- **provider `__init__.py` 必须 ImportError 守卫**：`openbb_core` 不在时，模块仍可被 `parse` 侧导入。
- **所有 `Fetcher` 的 `aextract_data` 必须传自定义 `response_callback`**（先判状态码再 `.json()`），错误消息不含 URL —— 直接沿用 `openbb_eodhd/models/_client.py` 的既有做法。
- **DuckDB 单写者**：`uvicorn --workers 1`；`Dockerfile` 与 `docker-compose.yml` 均不得改。
- **凭证**：仅 `Settings` 读取，任何日志/响应不得回显；`/api/v1/sources` 只返回 `requires_key: bool`。
- **`DEMO_MODE=1` 时**：禁用 `POST /api/v1/config/reload`、隐藏设置页按钮、顶栏加 `Demo · 数据可能延迟` 徽标、`Cache-Control: public, max-age=300`。

---

## 8. 待明确事项（仅列影响实现的）

| # | 事项 | 影响 | 建议默认值（不确认即执行） |
|---|---|---|---|
| Q-A | **BGeometrics 端点与 slug 未实证**。免费档文档口径与实测可能不一致（如 `/v1/{metric}` 全历史 vs `/v1/{metric}/{day}` 单日） | T05 首个动作；若 slug 不符，`parse.py` 需适配 | T05 首日跑 `scripts/spike_bgeometrics.py`（≤3 次真实请求）确认 9 个序列；`parse` 做「字段名白名单 + 首列日期自动识别」容错；确认结果写入 `docs/indicators.md` |
| Q-B | **AHR999 指数拟合参数**。设计文档只说「参数外置」未给数值 | 数值可比性；用户会拿它对比公开 AHR999 | 默认 `ahr999_fit = {anchor_date: 2009-01-03, a: -2.66167155, b: 5.118284206}`，即 `fit(d) = 10^(a + b*log10(d))`，`d` = 距 anchor 的天数；`ahr999 = (P/MA200) * (P/fit)`；全部写进 `weights.yaml` 同级 `config/indicators.yaml` 可改 |
| Q-C | **SOPR 的 `vote=0` 区间**。设计文档写「≈1.0」，无边界 | 大量日常值落在边界上，会频繁抖动 | 取 `[1.00, 1.05)` → `vote=0`，`[1.05,1.10)` → `+1`（见 §4.4）；理由是 SOPR 长期均值略高于 1，把 1.0 设为下沿可减少无意义跨档 |
| Q-D | **200W MA 卡片显示值**。PRD 6.1 写「价格 / 200 周均线位置」，未说明是 MA 值还是比率 | 卡片语义；投票逻辑 | 卡片主值 = `price / ma200w`（比率，走分位投票）；详情页画「价格 + MA200W」双线。理由：MA 绝对值本身无法做跨周期分位比较 |
| Q-E | **STH-RP / LTH-RP 合并卡的主值** | 同上 | 主值 = `sth_rp / lth_rp` 比率（分位投票）；详情页双线显示各自 USD 值；`sub_series=["sth_rp","lth_rp"]` |
| Q-F | **EODHD 适配器引入方式**：vendored 到 `src/openbb_eodhd/` 还是 pip 依赖 | 许可证与升级路径 | **pip 依赖** `openbb-eodhd>=0.1.0`（私有/公开源皆可），另开 PR 向上游提 `CryptoHistorical`；本地开发用 `[tool.uv.sources]` 指 path。理由：避免 fork 漂移，AGPL 兼容无问题 |
| Q-G | **demo 托管平台**（PRD Q1） | P0-13 实现方式 | GitHub Actions 构建镜像 → Fly.io / Render 免费层（含持久卷）；本设计只保证 `DEMO_MODE=1` 行为契约，平台选择在 T13 落地时定 |
| Q-H | **首次拉数阻塞时长上限** | 冷启动体验 | `INGEST_STARTUP_TIMEOUT_S = 45`；超时则先放行页面（N/A + "数据拉取中"），后台继续。可 env 覆盖 |
| Q-I | **价格历史起点** | 分位窗口长度 | mempool 从 `2018-01-01` 起请求（实际返回自 2018 首个可用日）；`ma200w` 需 1400 天，故 2018 起足够 |
| Q-J | **是否需要 `/api/v1/i18n/{lang}`** | 多一个端点 | 保留（支持自定义部署替换词典）；前端优先读 `/static` 下的 `i18n/*.json`（可缓存），失败再回退到 API |

---

## 9. 附：与设计文档的偏差说明

| 设计文档表述 | 本文结论 | 原因 |
|---|---|---|
| 「前端：Chart.js/HTMX」 | 只用 Chart.js，不用 HTMX | 4 个交互中 3 个是纯客户端状态变更（§2.4） |
| 「数据处理：pandas / polars」 | 只用 pandas | OpenBB 标准模型输出即 pandas，双栈无收益 |
| 「src/openbb_eodhd/ 复用/扩展用户适配器」 | 作为 pip 依赖，仅新增 `models/crypto_historical.py` | 避免 fork 漂移（Q-F） |
| 「SOPR ≈1.0」 | 明确为 `[1.00, 1.05)` | 消除边界歧义（Q-C） |
| 设计文档未提 DuckDB 单写者 | 明确 `--workers 1` + 进程内刷新 | 运行时硬约束，必须写死 |

---

*文档结束。评审通过后由工程师按 §6 任务顺序实现。*
