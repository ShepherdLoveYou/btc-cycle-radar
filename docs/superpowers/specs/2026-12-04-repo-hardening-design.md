# BTC 周期雷达 · 仓库门面与工程规范优化

- 日期：2026-12-04
- 状态：待批准
- 范围：README、仓库元数据、CI、工程文档。**不改应用行为、不改 API、不加指标。**

## 1. 意图与原因

仓库已公开、Pages 已上线、视觉已重做，但作为开源项目还缺两样东西：一是别人打开仓库时能立刻明白这是什么、怎么用、好不好用；二是工程上的基本可信度——CI 必须是绿的，贡献者得知道怎么进。

体检结论：

- **CI 红**：最新提交 `25c5479` 的 CI 失败，Pages 却是绿的。`test_static_export_contract.py` 在 CI 空数据目录下调 `/api/v1/snapshot` 得到 503；本地则因 DuckDB 被 dev server 占用而静默 `skip`。同一个测试两处都不可信。
- **README**：191 行，中英逐节并列但节奏不统一（有的子标题只有中文）；只有 2 个 badge；无在线 Demo 链接、无截图、无目录、无"为什么做这个"。
- **仓库元数据**：description 空、无 topics、无 tag/release。
- **工程规范**：mypy 在 dev 依赖里但 CI 不跑；无 CONTRIBUTING / CHANGELOG / SECURITY；Actions 有 Node 20 弃用警告。
- **整体覆盖率 85%、领域层 86%**，这块健康，不需要动。

## 2. 目标 / 非目标 / 反目标

**目标**
- `main` 的 CI 全绿，且静态导出测试在任何环境（空数据、dev server 在跑）都真实执行、不再 skip。
- README 保持逐节中英并列，但排版统一、可读、完整，有门面元素。
- 仓库元数据和工程文档达到"别人愿意贡献"的基线。
- 发布 v0.1.0，让版本号有据可查。

**非目标**
- 不加新指标、新数据源（此前调研的 Kote / Coin Metrics 免费档均为非商用许可，公开仓库接了有授权风险）。
- 不改任何应用代码行为、API 契约、可视化设计。
- 不把 README 拆成两份完整文档。

**反目标（做了就算失败）**
- README 变成中英文逐句混排的墙。
- 测试用 `skip` 或宽松断言掩盖环境问题。
- 为了"美观"删掉现有有效信息（10 指标表、阶段阈值表、降级矩阵、许可证说明都要保留）。

## 3. 约束

- README 的每节固定形态：`## N. 中文标题 / English Title` → 中文内容 → `**EN**` 小标 → 英文内容。短内容（配置表、指标表）用中英双语表头；代码块不分语言。
- **编号规则（唯一口径）**：`## 0. 目录 / Contents` 也参与编号，不存在无编号的 H2。新增「为什么」为 §1 后，内容节共 **11 节**（1–11），目录列 11 个锚点。所有跨文档引用按新号：新增指标 = §5，新增数据源 = §6。
- 现有 README 的所有有效信息必须保留，只允许重排、补全、美化。
- CI 用 `uv sync --frozen --all-extras`；测试 160 项为基线；领域层覆盖率 86% 不应下降。
- `scripts/export_static.py` 当前只接受 `--out`，通过 `Settings()` 读取 `DATA_DIR`。
- 仓库已公开，Pages 从 `main` 部署；`.env` 与 `data/` 已被 gitignore。
- 所有新文档用中文为主、保留必要英文术语；README 按 §3 的双语形态。

## 4. 方案（已选 B）

| 方案 | 内容 | 取舍 |
|---|---|---|
| A 只做门面 | README + 仓库描述/topics + tag | CI 继续红，工程欠账不动 |
| **B 门面 + 工程规范** | A + CI 修复 + mypy + 贡献文档 + Actions 升级 | ~10–15 文件，但成为可信开源仓库 |
| C B + 功能扩展 | 再加新指标/数据源 | 授权风险，且超出"优化仓库"的范围 |

选 B。

## 5. CI 修复方案

### 5.1 根因

`tests/integration/test_static_export_contract.py` 把 `export_static.py` 当子进程跑，脚本内部 `create_app()` 从默认 `DATA_DIR` 读库：

- CI：仓库里没有 `data/*.duckdb`（gitignore），`/api/v1/snapshot` 返回 503 → 子进程退出码 1 → 测试失败。
- 本地：dev server 占用 DuckDB 写锁 → 测试用 `_db_is_locked()` 主动 `pytest.skip`，保护形同虚设。

### 5.2 修法

1. `scripts/export_static.py` 增加 `--data-dir <path>` 参数，传给 `Settings(data_dir=...)`，不改默认值。
2. 把 `tests/conftest.py` 里的 `build_price_frame` / `build_onchain_frame` 提取到 `tests/helpers/seed.py`，conftest 从那里 import，保持现有 fixture 行为不变。
3. 测试改为：在 `tmp_path` 下用 `DuckDBStore` 建文件库 → 用种子函数写入价格与链上数据 → 关闭连接 → 子进程执行 `export_static.py --out <tmp> --data-dir <tmp_path>`。
4. **删除** `_db_is_locked()` 与所有 `pytest.skip` 分支。测试无论在 CI 还是本地 dev server 在跑，都真实执行。
5. 测试断言保持现有内容（STATIC 标记、无绝对路径、vendor 文件、无 Chart.js），并追加一条：导出的 `snapshot.json` 里 stage 非空，证明种子数据真的被读到。

## 6. README 改造方案

### 6.1 统一形态

```
# BTC Cycle Radar
[CI] [Pages] [License] [Python 3.13] [160 tests]

> 一句话定位（中） / One-line positioning（英）

[在线 Demo ↗](https://shepherdloveyou.github.io/btc-cycle-radar/)
![首屏截图](docs/assets/screenshot-overview.png)

## 0. 目录 / Contents
（11 个锚点，中英同名）

## 1. 为什么做这个 / Why
中文段落

**EN**
English paragraph

## 2. 快速开始 / Quick Start
...
```

- 每个 `##` 标题用 `## N. 中文 / English`；`###` 子标题同样双语，不再出现纯中文子标题。
- 正文固定顺序：中文 → `**EN**` → 英文。不逐句穿插。
- 表格表头写 `中文 / English`；代码块只有一种，不重复。
- 目录用锚点，方便两种语言的读者跳到自己要的段落。

### 6.2 新增/补全内容

- **为什么做这个**：一段中文 + 一段英文，说明"专家打分卡不是预测模型"的定位（现有免责声明里有，前置到开头）。
- **在线 Demo 与截图**：从公开 Pages 站截取首屏 + 指标区两张 PNG，放 `docs/assets/`；README 内嵌首屏图。
- **badges**：CI workflow、Pages deploy、license、Python、测试数。
- **目录**：11 个锚点（§1–§11），与最终编号一致。
- **Quick Start 补全**：**只翻译说明文字，代码块共用一份**。三种方式（Docker / uv / 测试）各保留一个代码块，前面中文说明 + `**EN**` 英文说明，不复制代码块、不出现多语言代码墙。
- **指标表 / 配置表 / 许可证表**：补英文表头或英文说明，保留全部现有行。
- **开发文档链接**：新增 CONTRIBUTING / CHANGELOG / SECURITY 的入口。

### 6.3 不动的内容

- 10 指标表、阶段阈值表、架构图、降级矩阵、运维约束、许可证与免责声明：全部保留原文，只做排版统一。

## 7. 工程规范补充

| 文件 | 内容 |
|---|---|
| `CONTRIBUTING.md` | 开发环境（uv sync）、测试与 lint 命令、新增指标/数据源流程指向 README §5/§6（按新编号）、commit 约定、PR 检查清单、禁止提交 `.env` |
| `CHANGELOG.md` | Keep a Changelog 格式；记录 `0.1.0` 的初始能力与本次视觉重设计 + 仓库优化 |
| `SECURITY.md` | 报告渠道（GitHub Security Advisory）、支持范围、密钥处理约定（EODHD key 只能进 Actions Secrets） |
| `.github/workflows/ci.yml` | 加 `uv run mypy src/btc_radar` 步骤；Actions 升到当前稳定主版本消除 Node 20 弃用警告 |
| `src/btc_radar/**/*.py` | 修复 mypy 基线错误（实测 **17 errors / 11 files**）：YAML 参数解包得到 `object`（`ahr999.py` / `ma200w.py`）、`date | None` 参与减法（`snapshot.py:473`）、`health` 状态字符串与 Literal 不匹配（`ingest.py:236`）、`dict` 不变性（`routes_api.py:181`）等。**不用 `ignore_errors` 或 `# type: ignore` 掩盖**，按真实类型补注解或收窄 |
| 仓库元数据 | description、topics（bitcoin / onchain / duckdb / fastapi / openbb / crypto-analysis）、tag `v0.1.0` + Release notes |

## 8. 需要改动的文件

- `README.md`（重排 + 补全 + 美化）
- `docs/assets/screenshot-overview.png`、`docs/assets/screenshot-cards.png`（新增）
- `CONTRIBUTING.md`、`CHANGELOG.md`、`SECURITY.md`（新增）
- `scripts/export_static.py`（加 `--data-dir`）
- `tests/conftest.py`（import 种子函数）
- `tests/helpers/seed.py`（新增）
- `tests/helpers/__init__.py`（新增）
- `tests/integration/test_static_export_contract.py`（改为自造数据、去掉 skip）
- `.github/workflows/ci.yml`（mypy + Actions 版本）
- 仓库设置：description / topics / tag / release

## 9. 验收标准

1. `main` 上 CI **success**，且日志里静态导出测试是 `passed` 不是 `skipped`。
2. 本地 dev server 在跑时执行 `uv run pytest -q`，静态导出测试仍 `passed`，不 skip。
3. `uv run ruff check .` 与 `uv run mypy src/btc_radar` 均通过。
4. README 每个 `##`（含 `## 0. 目录 / Contents`）都符合 `N. 中文 / English`，没有纯中文的 `###`；目录 11 个锚点全部可达；`CONTRIBUTING.md` 的 §5/§6 交叉引用正确。
5. GitHub 仓库首页显示 description、topics、Demo 链接与首屏截图。
6. `v0.1.0` release 存在，CHANGELOG 有对应条目。
7. README 保留原有 10 指标表、阶段表、架构图、降级矩阵、许可证说明。

## 10. 留给实现者的决定

- badge 的具体组合与顺序（建议 5 枚：CI / Pages / License / Python / tests）。
- 截图的裁切范围（建议 1440×900 首屏 + 指标区两张，避免整页长图）。
- CONTRIBUTING 的详略（建议一页内，不重复 README 已有内容）。
- mypy 若发现大量历史类型问题：优先修 `src/btc_radar`，vendored 的 `src/openbb_*` 可用 per-module 配置排除，但要在文档里写明理由。

## 11. 实现性评审的裁决

评审提出的 3 个问题，逐条定案：

| # | 问题 | 裁决 |
|---|---|---|
| 1 | README 章节编号前后矛盾（目录无编号、10 节 vs 11 节、跨文档引用失效） | 统一为 **`## 0. 目录 / Contents` + 内容 §1–§11**；目录列 11 个锚点；`CONTRIBUTING.md` 引用 README §5 / §6；验收按此判定。 |
| 2 | 远端写操作是否真的执行 | **真的执行**。用户在已批准的 B 方案里明确包含「发 v0.1.0 tag」，且此前已授权建仓与推送。用 `gh` 设置 description / topics、创建 tag `v0.1.0` 与 Release；Release notes 直接复用 `CHANGELOG.md` 的 `0.1.0` 条目，不另写一份。 |
| 3 | Quick Start 英文版与「代码块只有一种」冲突 | **只翻译说明文字，代码块共用一份**。三种方式各一个代码块，前面中文说明 + `**EN**` 英文说明；不复制代码块。§3 的约束保持不变。 |
