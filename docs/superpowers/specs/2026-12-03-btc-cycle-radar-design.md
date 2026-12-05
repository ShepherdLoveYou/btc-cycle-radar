# BTC Cycle Radar — 设计文档

日期：2026-12-03
状态：待审批
作者：主理人（齐活林 / Qi）整理自与用户的对话

## 1. 意图与为什么

用户想要一个**自己看、给别人用、并且开源**的 BTC 链上周期分析工具：把 Puell Multiple、SOPR、STH-RP / LTH-RP、MVRV Z-Score、AHR999 等尽可能全的指标聚合起来，回答"当前价格处于周期什么阶段、是不是底部"。

三个用途叠加带来一个决定性约束：**给别人用 + 开源**，意味着数据源不能强依赖用户私有 key，否则别人 clone 下来跑不起来。这直接排除了"只用 Glassnode 付费 API"的方案。

用户明确提出：**用 OpenBB 做底座**、**尽可能复用开源组件、不重复造轮子**、**遵循 SOLID 与系统设计最佳实践**。用户自有 EODHD 付费订阅（月付，每日 10 万次请求额度）并已有开源适配器。

## 2. 目标 / 非目标 / 反目标

**目标**
- 一个可自托管、可开源的 BTC 周期分析应用（后端 + 轻量前端）
- 聚合用户点名的全部核心指标，分批扩展至 20+ 个链上/周期指标
- 输出一个可解释的"当前阶段"判断（底部/积累/扩张/顶部/派发等），每个判断可下钻到支撑指标
- 默认零配置可跑（免费数据源），可选填 key 解锁更高覆盖
- 架构遵循 SOLID：数据源可插拔、指标计算与 I/O 解耦、可单测
- 中英双语界面切换（用户自用中文 + 国际开源受众）

**非目标**
- 不做交易执行、不做自动策略、不给投资建议（只做数据呈现与阶段分类）
- 不做全链索引、不做实体聚类（不自建 UTXO 历史数据库）
- 不做实时高频（日线级别足够）
- 不做完整策略回测（只做最小可信度验证）

**反目标（做了反而算失败）**
- 把 EODHD key 或任何凭证硬编码进仓库
- 把"阶段判断"包装成玄学分数而无指标可追溯
- 为了指标数量牺牲数据可解释性

## 3. 约束

| 约束 | 来源 | 影响 |
|---|---|---|
| OpenBB 做底座 | 用户明确要求 | 数据层走 OpenBB provider 体系 |
| 数据源分层：EODHD（价格/宏观）+ 免费链上 API | 实测 EODHD 无链上指标 | 链上指标必须另接 |
| 凭证不入库、环境变量注入 | 安全 | `.env` + `.gitignore`，用户已被告知 key 需轮换 |
| 本机工具链 | 实测 | scoop / Docker / Python 3.13 / uv / git 均可用；必须用虚拟环境 |
| 许可证 | 用户适配器为 AGPL-3.0-only | 本项目需兼容 AGPL；OpenBB 生态同为 AGPL/GPL 家族 |
| 零配置可跑 | 开源 + 给别人用 | 默认数据源必须免 key |
| BGeometrics 免费档限流 | 实测 429 | **每小时仅 10 次请求**；必须 DuckDB 缓存 + 每日增量 + 请求节流 |
| BGeometrics 免费档历史深度 | 实测 | MVRV/SOPR 自 **2022-12-03** 起（约 4 年），非全历史；分位窗口与校验点需适配 |
| 免费价格源 | 实测 | mempool.space `/api/v1/historical-price` 免 key、2018 至今可用 |

## 4. 已确认的用户决策（Grill 结果）

| 决策点 | 选择 | 理由 |
|---|---|---|
| 前端形态 | 轻量自研前端（FastAPI + Chart.js/HTMX） | clone 即跑、依赖少、开源友好 |
| 部署形态 | 本地 Docker + 公开 demo | 兼顾自用与开源传播 |
| 阶段权重 | 外置 YAML 配置 | 代码纯净、高级用户可改、无需额外 UI |
| 界面语言 | 中英双语切换 | 自用中文 + 国际受众 |
| 指标范围 | 分批：先核心后扩展 | **首批 = P0 十个指标**（见第 7 节）；P1/P2 后续 PR |
| 数据缓存 | 本地 DuckDB 缓存 | 降低 API 依赖、速度快、可离线回看 |
| 回测验证 | 最小验证 | 历史公认底部/顶部校验阶段标签，不做完整策略回测 |
| 代码托管 | GitHub 新建公开 repo（CrisisAlpha-Lab 组织） | 与已有适配器同 namespace，CI 用 GitHub Actions |

## 5. 方案对比与选择（Approaches）

### 方案 A：EODHD + OpenBB 数据层 + BGeometrics 免费 API + 自建指标（已选）
- 默认价格：mempool.space（免 key，保证零配置可跑）
- EODHD：可选增强（宏观、情绪、更高质量 OHLCV，通过扩展用户现有 OpenBB 适配器）
- BGeometrics：248+ 链上/周期指标免费 API（MVRV/SOPR/Puell/NUPL/HODL Waves/STH-LTH 等）
- 自建：AHR999、Mayer Multiple、综合阶段判断（纯函数 + 单测）
- UI：轻量自研前端（用户已确认）
- 优点：架构干净、SOLID、可插拔、零额外成本、满足"OpenBB 底座"
- 缺点：多一层 OpenBB 抽象；需扩展现有适配器

### 方案 B：EODHD + 纯 Python 自建（不用 OpenBB）
- 直接 REST 调用，自己写 FastAPI + 前端
- 优点：简单直接
- 缺点：违背"OpenBB 底座"诉求；数据源切换要改代码
- **未选**：用户已明确要 OpenBB

### 方案 C：自建 Bitcoin Core 全节点，从 UTXO 算全部指标
- 优点：完全自主、数据可信
- 缺点：工程量巨大（UTXO 历史索引 + 实体聚类）、存储数百 GB
- **未选**：开源项目不划算，且用户要"不重复造轮子"

## 6. 系统架构

```
┌─────────────────────────────────────────────────────────────┐
│  展示层  轻量自研前端（Chart.js/HTMX），中英双语             │
│  - 周期总览仪表盘（阶段 + 核心指标）                        │
│  - 指标详情图（MVRV Z / SOPR / Puell / HODL Waves ...）     │
└────────────────────────┬────────────────────────────────────┘
                         │ REST
┌────────────────────────▼────────────────────────────────────┐
│  应用层  FastAPI service                                    │
│  - /api/snapshot   当前阶段 + 全指标快照                    │
│  - /api/indicator/{name}  单指标历史                        │
│  - /api/stage      阶段判断详情（含支撑证据）               │
│  - /api/i18n       语言切换                                 │
└────────────────────────┬────────────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────────────┐
│  领域层（纯函数，无 I/O，可单测）                            │
│  - 指标计算：AHR999, Mayer Multiple, 分位数, 阶段规则        │
│  - 阶段判定引擎：多指标投票 + 可解释理由（权重读 YAML）     │
│  - 最小验证：历史公认底部/顶部校验点                        │
└────────────────────────┬────────────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────────────┐
│  缓存层  DuckDB（本地文件）                                  │
│  - 首次拉取落盘，后续只读本地 + 每日增量                    │
│  - 支持离线回看，降低 API 依赖                              │
└────────────────────────┬────────────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────────────┐
│  数据层  OpenBB Platform provider 体系                      │
│  ├─ mempool.space（免 key 默认价格源，2018 至今）           │
│  ├─ openbb-eodhd（用户已有，AGPL-3.0，可选增强）            │
│  │    └─ 扩展：CryptoHistorical 模型 → BTC-USD.CC 日线 OHLCV│
│  ├─ openbb-bgeometrics（新建 provider）                     │
│  │    └─ 链上指标（免费档 10 req/h，2022-12 起）            │
│  └─ 统一标准模型 → DataFrame                                │
└─────────────────────────────────────────────────────────────┘
```

**SOLID 映射**
- SRP：provider 只管取数，领域层只管算，API 只管编排
- OCP：新增数据源 = 新增 provider，不改上层
- LSP：所有 provider 输出统一模型（DataFrame + schema）
- ISP：指标按需加载，不强制全量拉取
- DIP：上层依赖抽象数据源接口，不依赖具体 API

## 7. 指标清单（按优先级，分批交付）

**第一批 P0 核心（用户点名必做，首批交付范围）**
| 指标 | 来源 | 说明 |
|---|---|---|
| Puell Multiple | BGeometrics | 矿工收入 / 365 日均 |
| SOPR（整体 + STH + LTH） | BGeometrics | 花费输出利润率 |
| STH-RP / LTH-RP（短/长期持有者实现价） | BGeometrics | 成本基准线 |
| MVRV Z-Score | BGeometrics | 市值/实现价 Z 分数 |
| AHR999 | 自建 | 需 BTC 价格 + 指数拟合，纯函数 |
| Mayer Multiple | 自建 | 价格 / 200 日均线 |
| Realized Price | BGeometrics | 链上实现价格 |
| NUPL | BGeometrics | 未实现盈亏 |
| MVRV Ratio | BGeometrics | 市值/实现市值 |
| 200W MA | 自建 | 长期牛熊分界 |

> 价格数据默认来自 mempool.space（免 key），EODHD 作为可选增强（宏观/情绪/更高质量 OHLCV）。AHR999、Mayer、200W MA 只依赖价格，因此零配置下可用。

**第二批 P1 扩展（架构预留，后续 PR）**
HODL Waves、Hashribbons、AVIV Z-Score、Reserve Risk、Stock-to-Flow、CDD / VDD、Supply in Profit/Loss、Accumulation Trend Score、LTH/STH Position Change、Exchange Netflow、MPI、Funding Rate、Open Interest、ETF Flows、DXY / M2 宏观

**第三批 P2 增强**
Cycle Extreme (composite)、On-Chain Risk Index、Bitcoin Macro Index、Price Temperature、Power Law Oscillator

## 8. 阶段判断引擎（核心逻辑）

**输入**：一组指标当前值 + 各自的历史分位数（percentile）
**输出**：阶段标签 + 可解释证据 + 置信度

### 8.1 vote 规则（主理人决定，可在评审时推翻）

采用**混合规则**，避免"一刀切"：

| 类型 | 适用指标 | vote 依据 |
|---|---|---|
| 有行业共识绝对阈值 | MVRV Z-Score、Puell、AHR999、SOPR、Mayer | 按绝对阈值分段映射到 -2..+2 |
| 无共识阈值、只看相对位置 | STH-RP/LTH-RP 比值、NUPL 分位等 | 按历史分位数分五档映射 |

绝对阈值表（写入 `config/weights.yaml`，可改）：

| 指标 | -2 | -1 | 0 | +1 | +2 |
|---|---|---|---|---|---|
| MVRV Z | < 0 | 0–1 | 1–2 | 2–3 | > 3 |
| Puell | < 0.5 | 0.5–1 | 1–2 | 2–3 | > 3 |
| AHR999 | < 0.45 | 0.45–0.8 | 0.8–1.2 | 1.2–2 | > 2 |
| SOPR | < 0.95 | 0.95–1.0 | ≈1.0 | 1.0–1.05 | > 1.05 |
| Mayer | < 0.8 | 0.8–1.0 | 1.0–1.5 | 1.5–2.4 | > 2.4 |

分位数规则：<10% → -2，10–30% → -1，30–70% → 0，70–90% → +1，>90% → +2。

**分位窗口**：使用**扩展窗口**（从数据起点到当前），最少 365 天；不足 730 天时输出 `confidence=low`。免费档链上数据自 2022-12 起，约 4 年，接近一个完整周期，可接受但需在 UI 标注窗口长度。

### 8.2 阶段映射

加权和 `score ∈ [-2, +2]`：

| score 区间 | 阶段 |
|---|---|
| ≤ -1.2 | 深度底部 / Capitulation |
| -1.2 ~ -0.35 | 积累 / Accumulation |
| -0.35 ~ 0.35 | 扩张 / Markup |
| 0.35 ~ 1.2 | 派发 / Distribution |
| > 1.2 | 狂热 / Euphoria |

**缺失指标处理**：缺失指标的权重从分母剔除并重新归一化（不记 0，避免拉偏）；有效权重覆盖率 < 60% 时输出 `confidence=low`，UI 明示。这样 P0 阶段不依赖 P1 指标也能给出判断。

> AHR999 区间参考：<0.45 抄底区、0.45–1.2 定投区、>1.2 高位区。

### 8.3 最小验证（受免费档历史限制调整）

- **链上指标**（2022-12 起）：校验 2022-11 附近（FTX 底部区间）应落在"深度底部/积累"；2024-03（前高突破）应落在"扩张/派发"。
- **价格类指标**（mempool 2018 起）：AHR999 / Mayer / 200W MA 可回测 2018-12 底部与 2021-11 顶部。
- 2017/2020 的链上校验点需付费数据，不在首批测试范围，文档中注明。

## 9. 关键技术与依赖

- **语言**：Python 3.13（uv 管理虚拟环境）
- **数据底座**：OpenBB Platform（openbb-core >=1.6,<3）
- **默认价格源**：mempool.space REST（免 key，`/api/v1/historical-price`）
- **EODHD 适配器**：复用 `github.com/CrisisAlpha-Lab/openbb-eodhd`，扩展 CryptoHistorical（可选增强）
- **链上 provider**：新建 `openbb-bgeometrics`（遵循 OpenBB provider 扩展规范，内置 10 req/h 节流）
- **API 层**：FastAPI + uvicorn
- **前端**：轻量自研 FastAPI + Chart.js/HTMX，中英双语（i18n JSON 文案）
- **缓存**：DuckDB（本地文件，首次拉取落盘 + 每日增量；BGeometrics 每日只拉一次以规避限流）
- **数据处理**：pandas / polars
- **配置**：Pydantic Settings + YAML 权重
- **测试**：pytest（纯函数单测 + fixture 数据，无网络依赖）
- **容器**：Dockerfile + docker-compose（本地一键起）
- **CI/CD**：GitHub Actions（测试 + 公开 demo 部署）
- **凭证**：`EODHD_API_KEY`、`BGEOMETRICS_API_KEY` 走环境变量，`.env.example` 留模板

## 10. 仓库与文件结构建议

```
btc-cycle-radar/
├── pyproject.toml              # uv 管理，AGPL-3.0
├── .env.example                # 仅键名，无值
├── .gitignore                  # 排除 .env / *.duckdb
├── README.md                   # 中英双语
├── config/
│   └── weights.yaml            # 阶段判定权重与阈值
├── src/
│   ├── btc_radar/
│   │   ├── api/                # FastAPI routes
│   │   ├── domain/             # 纯函数指标 + 阶段引擎
│   │   ├── providers/          # OpenBB provider 封装与降级
│   │   ├── cache/              # DuckDB 缓存层
│   │   ├── i18n/               # 中英文案 JSON
│   │   └── config.py
│   ├── openbb_eodhd/           # 复用/扩展用户适配器（或作为依赖）
│   └── openbb_bgeometrics/     # 新建 provider
├── static/                     # Chart.js/HTMX 前端资源
├── tests/
│   ├── fixtures/
│   └── test_*.py
├── .github/workflows/          # CI + demo 部署
└── docs/
```

## 11. Builder 审查结论（已闭环）

| 审查问题 | 处理 |
|---|---|
| 零配置时价格从哪来？ | 已实测：mempool.space 免 key、2018 至今可用，作为默认价格源；EODHD 降为可选增强 |
| vote 函数 / 分位窗口 / 区间边界 | 已在 8.1–8.2 明确定义（混合规则 + 扩展窗口 + 五档映射） |
| BGeometrics 免费档历史深度 | 已实测：2022-12-03 起；最小验证已按此调整（8.3） |
| P1 是否在首批 | 已明确：首批只做 P0 十个，P1/P2 后续 PR（第 7 节） |

## 12. 风险与缓解

| 风险 | 缓解 |
|---|---|
| BGeometrics 免费档每小时仅 10 次请求 | DuckDB 缓存 + 每日单次增量 + 指数退避重试；批量端点优先 |
| BGeometrics 免费档历史仅约 4 年 | 分位窗口标注长度；价格类指标用 mempool 长历史补足；付费档可解锁更长历史 |
| 用户 key 已暴露 | 已提醒轮换；仓库仅留 `.env.example` |
| OpenBB 生态经历组织变动（OpenBQ/FINOS） | 锁定版本范围，provider 写法遵循标准接口，降低迁移成本 |
| 阶段判断被认为"玄学" | 每阶段输出附指标分位数与贡献，完全可下钻 + 历史校验点测试 |
| AHR999 指数拟合参数争议 | 参数外置可配置，文档写明公式与拟合区间 |
| 中英双语维护成本 | 文案集中 JSON 管理，缺失键回退中文 |
