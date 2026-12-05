# 指标口径 / Indicator Reference

> 仅供研究，不构成投资建议。For research only. Not investment advice.

本文是 P0 十指标的唯一口径说明。所有阈值、权重与阶段分界以
[`config/weights.yaml`](../config/weights.yaml) 为准；派生指标参数以
[`config/indicators.yaml`](../config/indicators.yaml) 为准。改配置后重启，
或在非 demo 模式调用 `POST /api/v1/config/reload` 热加载。

---

## 1. 数据源与限制 / Data sources

| 数据源 | 用途 | 凭证 | 免费档限制 | 已知口径差异 |
|---|---|---|---|---|
| `mempool.space` | BTC 日频 OHLCV（2010 至今） | 无 | 全量历史单次约 3.8 MB，本地聚合为 UTC 自然日 | 单一价格源，交易所停摆日可能无数据 |
| BGeometrics | 7 个链上序列（MVRV/Puell/SOPR/NUPL/RP 等） | 免费档免 key | **10 请求/小时**；**历史自 2022-12-03**；端点 slug 未全部实证 | 免费档可能返回字段名不固定，`parse.py` 采用「显式字段优先 + 首个数值字段兜底」 |
| EODHD | 可选价格增强 | `EODHD_API_KEY` | 按套餐 | 仅在配置了 key 时进入降级链；402/429 统一降级 |

**降级链**：价格 `mempool → eodhd（有 key）→ DuckDB 缓存（stale）`；
链上 `bgeometrics → DuckDB 缓存（stale）→ N/A`。上游 429 永不以 429 透传给浏览器。

**BGeometrics 端点 slug**：运行期以 [`src/openbb_bgeometrics/catalog.py`](../src/openbb_bgeometrics/catalog.py)
的 `SERIES` 为唯一真源，可用环境变量 `BGEOMETRICS_ENDPOINT_<ID>` 覆盖，无需改代码。
`config/indicators.yaml` 的 `bgeometrics.slugs` 供一次性验证脚本覆盖使用；
若在那里改了 slug，必须同步回 catalog/环境变量，否则实测与线上采集不一致。
免费档 10 req/h 意味着单次采集必须控制在 10 个序列以内（`services/ingest.py` 已保证）。

---

## 2. P0 十指标 / The ten P0 indicators

| # | ID | 中文名 | 英文名 | 公式 / 口径 | 数据源 | 投票依据 | 已知局限 |
|---|---|---|---|---|---|---|---|
| 1 | `mvrv_z` | 市值实现价值 Z 分数 | MVRV Z-Score | `(市值 − 实现市值) / 市值标准差` | BGeometrics `/mvrv-zscore` | 绝对阈值 | 标准差口径由上游给出；免费档历史仅自 2022-12-03，跨周期分位不可靠 |
| 2 | `puell` | 普尔倍数 | Puell Multiple | `矿工日收入 / 365 日均值` | BGeometrics `/puell-multiple` | 绝对阈值 | 减半后收入台阶变化，阈值需随周期复核；上游 slug 待实测 |
| 3 | `sopr` | 花费产出利润率 | SOPR | `花费输出价值 / 创建时价值`；含 STH/LTH 子线 | BGeometrics `/sopr`（`/sth-sopr`、`/lth-sopr`） | 绝对阈值 | 交易所内转账与手续费会扰动；子线可能缺数 |
| 4 | `mvrv_ratio` | 市值实现价值比率 | MVRV Ratio | `市值 / 实现市值` | BGeometrics `/mvrv` | 分位 | 与 `mvrv_z` 高度相关，权重较低以避免重复投票 |
| 5 | `nupl` | 净未实现盈亏 | NUPL | `(市值 − 实现市值) / 市值` | BGeometrics `/nupl` | 分位 | 与 MVRV 族同源，非独立信号；上游字段可能为 `nupl` 或首列数值 |
| 6 | `realized_price` | 实现价格 | Realized Price | 全市场 UTXO 按最近转移价格加权的平均持仓成本 | BGeometrics `/realized-price` | 分位 | 忽略丢失币与交易所余额，属于近似成本基准 |
| 7 | `sth_rp` / `lth_rp` | 短/长期持有者实现价 | STH/LTH Realized Price | 卡片主值 = `sth_rp / lth_rp`；子线保留各自 USD 值 | BGeometrics `/sth-realized-price`、`/lth-realized-price` | 分位 | STH/LTH 以 155 天为界（上游口径）；比值对两个分母同时敏感 |
| 8 | `ahr999` | AHR999 囤币指标 | AHR999 | `(P / MA200) × (P / fit(d))`，`fit(d)=10^(a+b·log10 d)` | 自建（价格 + 拟合） | 绝对阈值 | 幂律拟合对锚点与系数极敏感，见 §3；`min_days=200` |
| 9 | `mayer` | 迈耶倍数 | Mayer Multiple | `P / SMA200` | 自建（价格） | 绝对阈值 | 200 日为简单移动平均，对极值敏感；前 199 天为 NaN |
| 10 | `ma200w` | 200 周均线位置 | 200W MA Ratio | `P / SMA1400` | 自建（价格） | 分位 | 需 1400 个自然日历史，前 1399 天为 NaN；价格源变更会影响数值 |

所有指标的 ID 均为 `snake_case`；阶段固定为五个值：
`capitulation / accumulation / markup / distribution / euphoria`。
API 路径统一带 `/api/v1` 前缀。

---

## 3. AHR999 拟合参数 / Fit parameters

名义公式（架构文档 §8-B / §8-Q-B）：

```
fit(d) = 10 ^ (a + b × log10(d))
ahr999 = (P / MA200) × (P / fit(d))
d      = 距锚点 2009-01-03 的自然日数（最小 1）
```

架构文档给出的名义参数为 `a = -2.66167155, b = 5.118284206`。
**注意**：直接代入该组系数，在 `d ≈ 6500` 时得到 `10^16.9`（约 7×10^16 USD），
使 `P/fit` 恒为 0、AHR999 恒定落在最低档（投票 -2），无法用于比较。

实际生效参数写在 `config/indicators.yaml`，采用可复现的公开币龄指数拟合口径
（币价 = `10^(5.84·log10(币龄) − 17.01)`）：

| 参数 | 值 | 位置 |
|---|---|---|
| `anchor_date` | `2009-01-03` | `config/indicators.yaml: ahr999.anchor_date` |
| `a` | `-17.01` | `config/indicators.yaml: ahr999.a` |
| `b` | `5.84` | `config/indicators.yaml: ahr999.b` |
| `ma_window` | `200` | `config/indicators.yaml: ahr999.ma_window` |

参数完全外置：如需对比其他拟合口径，改 `config/indicators.yaml` 后重启即可，
不需要碰领域层代码。`mayer.ma_window = 200`、`ma200w.ma_window = 1400` 亦在同文件。

---

## 4. 阈值表与阶段映射 / Thresholds & stages

来源：`config/weights.yaml`。权重合计 1.00，加载时校验键集合与注册表一致、
区间无重叠无空洞、边界严格递增。

### 4.1 绝对阈值指标（`vote_basis: absolute`）

| 指标 | 权重 | -2 | -1 | 0 | +1 | +2 |
|---|---:|---|---|---|---|---|
| `mvrv_z` | 0.15 | `< 0` | `[0, 1)` | `[1, 2)` | `[2, 3)` | `≥ 3` |
| `puell` | 0.12 | `< 0.5` | `[0.5, 1)` | `[1, 2)` | `[2, 3)` | `≥ 3` |
| `sopr` | 0.12 | `< 0.95` | `[0.95, 1.0)` | `[1.0, 1.05)` | `[1.05, 1.10)` | `≥ 1.10` |
| `ahr999` | 0.12 | `< 0.45` | `[0.45, 0.8)` | `[0.8, 1.2)` | `[1.2, 2)` | `≥ 2` |
| `mayer` | 0.10 | `< 0.8` | `[0.8, 1.0)` | `[1.0, 1.5)` | `[1.5, 2.4)` | `≥ 2.4` |

### 4.2 分位指标（`vote_basis: percentile`）

`nupl` 0.10、`mvrv_ratio` 0.08、`realized_price` 0.07、`sth_lth_rp` 0.07、
`ma200w` 0.07。扩展窗口分位，少于 365 天不出分位、少于 730 天置信度至少降为 `low`。

| 分位区间 | 投票 |
|---|---:|
| `< p10` | -2 |
| `[p10, p30)` | -1 |
| `[p30, p70)` | 0 |
| `[p70, p90)` | +1 |
| `≥ p90` | +2 |

### 4.3 阶段判定

阶段分数 = 有效指标投票（`-2..+2`）按权重加权平均；缺失指标从分母剔除并重新归一化。
覆盖率 < 0.60 或有效权重不足时置信度降为 `low`。

| 分数区间 | 阶段 |
|---|---|
| `score ≤ -1.2` | 深度底部 / Capitulation |
| `-1.2 < score ≤ -0.35` | 积累 / Accumulation |
| `-0.35 < score ≤ 0.35` | 扩张 / Markup |
| `0.35 < score ≤ 1.2` | 派发 / Distribution |
| `score > 1.2` | 狂热 / Euphoria |

边界值都在 `config/weights.yaml: stage.boundaries`，可在 `(-2, 2)` 内调整。

---

## 5. 端点验证记录 / Endpoint probe log

下面的 markers 由 `scripts/spike_bgeometrics.py --allow-network` 自动维护。
未运行过真实探测时保持「未执行」，测试与默认脚本都不会联网。

<!-- BGEOMETRICS_SPIKE_BEGIN -->
**状态：未执行真实探测。** 运行 `uv run python scripts/spike_bgeometrics.py --allow-network`
（≤3 次真实请求）后，本段会被自动替换为序列 / slug / HTTP 状态 / 样本字段表。
<!-- BGEOMETRICS_SPIKE_END -->

---

## 6. 开发期工具 / Developer tools

```bash
# 一次性确认 BGeometrics slug（默认 dry-run，不联网）
uv run python scripts/spike_bgeometrics.py
uv run python scripts/spike_bgeometrics.py --allow-network

# 录制上游响应到 tests/fixtures/（默认 dry-run，需 --allow-network）
uv run python scripts/record_fixtures.py
uv run python scripts/record_fixtures.py --allow-network --source bgeometrics --series sopr puell
```

两个脚本默认不联网；录制的 fixture 裁剪到约 30 行，测试永远离线运行。
