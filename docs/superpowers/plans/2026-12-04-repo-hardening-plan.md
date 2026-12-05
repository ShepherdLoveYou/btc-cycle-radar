# 仓库门面与工程规范优化 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 修好红掉的 CI、消除测试的环境耦合，并把 README 与仓库元数据做成可信的开源项目门面。

**Architecture:** 测试侧用临时文件数据库 + fixture 种子自造数据，彻底切断对本地 `data/*.duckdb` 的依赖；文档侧按统一的中英并列形态重排 README，不拆成两份；CI 侧把 mypy 纳入门禁并升级 Actions 主版本。应用运行时代码行为不变。

**Tech Stack:** Python 3.13 · uv · pytest · mypy · ruff · FastAPI TestClient · DuckDB · `gh` CLI · Playwright（截图）

**Spec:** `docs/superpowers/specs/2026-12-04-repo-hardening-design.md`

## Global Constraints

- README 每个 `##` 都是 `## N. 中文 / English`，包括 `## 0. 目录 / Contents`；内容节 §1–§11 共 11 节；无纯中文 `###`。
- 正文顺序固定：中文 → `**EN**` → 英文。代码块三者共用一份，不复制。
- 跨文档引用：新增指标 = README §5，新增数据源 = README §6。
- 保留 README 现有全部有效信息（10 指标表、阶段阈值表、架构图、降级矩阵、运维约束、许可证、免责声明）。
- 测试基线 160 项；领域层覆盖率 86% 不得下降；静态导出测试**禁止** `pytest.skip`。
- CI 用 `uv sync --frozen --all-extras`；mypy 修真实类型，不用 `ignore_errors` / `# type: ignore` 掩盖。
- 不改应用行为、不改 API 契约、不加指标/数据源。
- 密钥不进仓库；`.env` 与 `data/` 已 gitignore。

## Review Focus

1. **CI 空数据目录**：`export_static.py` 在 CI 里对 `/api/v1/snapshot` 拿到 503 会让子进程退出 1 —— Task 1 用种子临时库证明任何环境都能导出。
2. **本地 dev server 锁库**：DuckDB 写锁让导出测试静默 skip，保护失效 —— Task 1 断言测试不再出现 skip，且 dev server 在跑时仍 passed。
3. **README 编号与死链**：新增「为什么」后节数变化，CONTRIBUTING 的 §4/§5 引用会失效 —— Task 4 显式校验编号与交叉引用。
4. **mypy 门禁形同虚设**：把 mypy 加进 CI 却留 17 个错误或靠 ignore 绕过 —— Task 2 要求 `uv run mypy src/btc_radar` 零错误，Task 5 才加 CI 步骤。
5. **Release 与 CHANGELOG 不一致**：tag `v0.1.0` 的 Release notes 与 CHANGELOG 条目各写一份会漂移 —— Task 6 从 CHANGELOG 提取同一段作为 Release body。

---

### Task 1: 静态导出测试去环境耦合

**Files:**
- Modify: `scripts/export_static.py`
- Create: `tests/helpers/__init__.py`、`tests/helpers/seed.py`
- Modify: `tests/conftest.py`
- Test: `tests/integration/test_static_export_contract.py`

**Interfaces:**
- Consumes: `tests/conftest.py` 现有的 `build_price_frame()` / `build_onchain_frame()` 实现。
- Produces: `scripts/export_static.py --data-dir <path>`；`tests.helpers.seed.build_price_frame()` / `build_onchain_frame()`。

- [ ] **Step 1: 写失败测试**

```python
# tests/helpers/seed.py：从 conftest.py 原样移出两个 builder，不改行为
# conftest.py 改为 from tests.helpers.seed import build_price_frame, build_onchain_frame

# tests/integration/test_static_export_contract.py 新断言
def test_export_uses_seeded_temp_db(tmp_path: Path) -> None:
    db_path = tmp_path / "seeded.duckdb"
    store = DuckDBStore(db_path).open()
    asyncio.run(_seed(store))          # upsert_price + upsert_indicator
    store.close()

    out = tmp_path / "site"
    result = subprocess.run(
        ["uv", "run", "python", "scripts/export_static.py",
         "--out", str(out), "--data-dir", str(tmp_path)],
        capture_output=True, text=True, timeout=300, check=False,
    )
    assert result.returncode == 0, result.stderr
    snapshot = json.loads((out / "data" / "snapshot.json").read_text(encoding="utf-8"))
    assert snapshot["data"]["stage"]["id"], "种子数据未被读取"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run pytest tests/integration/test_static_export_contract.py -q`
Expected: FAIL（`unrecognized arguments: --data-dir`）

- [ ] **Step 3: 实现 `--data-dir`**

`scripts/export_static.py` 的 `main()` 加 `parser.add_argument("--data-dir", type=Path)`；`export()` 增加 `data_dir: Path | None = None`，构造 `Settings(data_dir=data_dir) if data_dir else Settings()`。

- [ ] **Step 4: 删除 skip 分支**

删掉 `_db_is_locked()`、`DB_PATH`、测试开头的 `pytest.skip`。测试改用 `tmp_path` 种子库，不再碰仓库 `data/`。

- [ ] **Step 5: 跑测试确认通过且不 skip**

Run: `uv run pytest tests/integration/test_static_export_contract.py -q -rs`
Expected: PASS，`skipped` 计数为 0。

- [ ] **Step 6: 提交**

```bash
git add scripts/export_static.py tests/helpers tests/conftest.py tests/integration/test_static_export_contract.py
git commit -m "fix(ci): make static export test hermetic with seeded temp DB"
```

---

### Task 2: 修复 mypy 基线

**Files:**
- Modify: `src/btc_radar/domain/indicators/{ahr999,ma200w}.py`
- Modify: `src/btc_radar/services/{snapshot,sources,ingest}.py`
- Modify: `src/btc_radar/api/routes_api.py`
- 其余报错文件按实测补齐

**Interfaces:**
- Consumes: 当前基线 `uv run mypy src/btc_radar` → 17 errors / 11 files。
- Produces: mypy 零错误，无新增运行时行为。

- [ ] **Step 1: 记录基线**

Run: `uv run mypy src/btc_radar > /tmp/mypy-baseline.txt 2>&1; tail -1 /tmp/mypy-baseline.txt`
Expected: `Found 17 errors in 11 files`

- [ ] **Step 2: 按类别修复**

- YAML 参数解包得到 `object`（`ahr999.py:42-44`、`ma200w.py:31`）：用 `cast(float, ...)` 或显式数值校验收窄，不改计算逻辑。
- `date | None` 参与减法（`snapshot.py:473`）：显式空值分支。
- `health` 字符串与 `Literal[...]` 不匹配（`ingest.py:236`）：按 `SourceStatus` 的 Literal 收窄。
- `dict` 不变性（`routes_api.py:181`）：签名改 `Mapping[...]`。
- 其余按报错逐个修真实类型。

- [ ] **Step 3: 验证**

Run: `uv run mypy src/btc_radar && uv run pytest -q`
Expected: mypy 无输出/零错误；pytest 160 项全过。

- [ ] **Step 4: 提交**

```bash
git add src/btc_radar
git commit -m "fix(types): resolve mypy baseline errors without ignores"
```

---

### Task 3: README 重排、双语补全与截图

**Files:**
- Modify: `README.md`
- Create: `docs/assets/screenshot-overview.png`、`docs/assets/screenshot-cards.png`

**Interfaces:**
- Consumes: Task 1 已绿的测试数 160；公开站 `https://shepherdloveyou.github.io/btc-cycle-radar/`。
- Produces: README 11 节内容 + §0 目录；两张截图。

- [ ] **Step 1: 写 README 结构契约测试**

```python
# tests/integration/test_readme_contract.py
import re
from pathlib import Path

TEXT = Path("README.md").read_text(encoding="utf-8")


def test_readme_numbered_bilingual_sections():
    heads = re.findall(r"^## (.+)$", TEXT, flags=re.M)
    assert heads[0] == "0. 目录 / Contents"
    numbered = [h for h in heads if re.match(r"^\d+\. ", h)]
    assert len(numbered) == 12, f"expected 0..11, got {numbered}"
    for h in numbered:
        assert " / " in h, h


def test_readme_keeps_core_tables():
    for marker in ("普尔倍数", "score ≤ -1.2", "mempool → eodhd", "AGPL-3.0-only"):
        assert marker in TEXT, marker


def test_no_chinese_only_h3():
    assert not [h for h in re.findall(r"^### (.+)$", TEXT, flags=re.M)
                if " / " not in h and not h.startswith("#")]
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run pytest tests/integration/test_readme_contract.py -q`
Expected: FAIL（当前是 `## 1. 三步启动 / Quick Start`，无 §0，部分 `###` 纯中文）

- [ ] **Step 3: 截图**

用 Playwright（`file:///D:/cache/npm/_npx/20ab391a33a6ea0a/node_modules/playwright/index.mjs`）访问公开站，1440×900 截首屏与指标区各一张，存 `docs/assets/`。

- [ ] **Step 4: 重写 README**

按 spec §6.1/§6.2：顶部 5 枚 badge（CI / Pages / License / Python / tests）+ 一句话定位 + Demo 链接 + 首屏截图；§0 目录 11 锚点；§1 为什么；§2–§11 沿用原 10 节内容并按「中文 → `**EN**` → 英文」统一。所有原表格与代码块保留。

- [ ] **Step 5: 跑测试确认通过**

Run: `uv run pytest tests/integration/test_readme_contract.py -q`
Expected: PASS

- [ ] **Step 6: 提交**

```bash
git add README.md docs/assets tests/integration/test_readme_contract.py
git commit -m "docs: restructure README into tidy bilingual sections"
```

---

### Task 4: 工程文档三件套

**Files:**
- Create: `CONTRIBUTING.md`、`CHANGELOG.md`、`SECURITY.md`

**Interfaces:**
- Consumes: README §5 / §6（Task 3 的最终编号）。
- Produces: 被 CI 与 Release 引用的规范文本。

- [ ] **Step 1: 写交叉引用测试**

```python
# 追加到 tests/integration/test_readme_contract.py
def test_contributing_points_to_renumbered_sections():
    text = Path("CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "README §5" in text and "README §6" in text
    assert "README §4" not in text


def test_changelog_has_010_entry():
    text = Path("CHANGELOG.md").read_text(encoding="utf-8")
    assert "0.1.0" in text
    assert "Lightweight Charts" in text
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run pytest tests/integration/test_readme_contract.py -q`
Expected: FAIL（文件不存在）

- [ ] **Step 3: 写三个文档**

- `CONTRIBUTING.md`：uv 环境、pytest/ruff/mypy 命令、指向 README §5/§6、commit 约定、PR 清单、禁止提交 `.env`。
- `CHANGELOG.md`：Keep a Changelog 格式；`0.1.0` 条目含初始能力 + 视觉重设计 + 本次仓库优化。
- `SECURITY.md`：GitHub Security Advisory 报告渠道、支持范围、EODHD key 只能进 Actions Secrets。

- [ ] **Step 4: 跑测试确认通过**

Run: `uv run pytest tests/integration/test_readme_contract.py -q`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add CONTRIBUTING.md CHANGELOG.md SECURITY.md tests/integration/test_readme_contract.py
git commit -m "docs: add contributing, changelog and security policy"
```

---

### Task 5: CI 加 mypy 与 Actions 升级

**Files:**
- Modify: `.github/workflows/ci.yml`
- 如有：`.github/workflows/{demo,pages}.yml`

**Interfaces:**
- Consumes: Task 2 的零错误 mypy。
- Produces: CI 全绿、无 Node 20 弃用注解。

- [ ] **Step 1: 修改 workflow**

在 `Lint (ruff)` 之后插入：

```yaml
      - name: Type check (mypy)
        run: uv run mypy src/btc_radar
```

把 checkout / setup-python / setup-uv / cache / upload-artifact / deploy-pages 升到当前稳定主版本，使 Actions 日志不再出现 Node 20 deprecated 注解。

- [ ] **Step 2: 本地验证等价命令**

Run: `uv run ruff check . && uv run mypy src/btc_radar && uv run pytest -q`
Expected: 三项全过。

- [ ] **Step 3: 提交并推送**

```bash
git add .github/workflows
git commit -m "ci: add mypy gate and upgrade actions"
git push origin main
```

- [ ] **Step 4: 等 CI 变绿**

Run: `gh run list --repo ShepherdLoveYou/btc-cycle-radar --workflow CI --limit 1 --json conclusion --jq '.[0].conclusion'`
Expected: `success`，且静态导出测试在日志中为 passed 而非 skipped。

---

### Task 6: 仓库元数据、Release 与最终验收

**Files:**
- 远端 GitHub 仓库状态（description / topics / tag / Release）

**Interfaces:**
- Consumes: Task 4 的 CHANGELOG `0.1.0` 条目、Task 5 的绿 CI。
- Produces: `v0.1.0` Release。

- [ ] **Step 1: 设置仓库元数据**

```bash
gh repo edit ShepherdLoveYou/btc-cycle-radar \
  --description "Self-hostable Bitcoin on-chain cycle radar with explainable five-stage scoring" \
  --add-topic bitcoin --add-topic onchain --add-topic duckdb --add-topic fastapi \
  --add-topic openbb --add-topic crypto-analysis
```

- [ ] **Step 2: 从 CHANGELOG 提取 0.1.0 段落作为 Release body**

```bash
python -c "..." > /tmp/release-body.md
gh release create v0.1.0 --title "v0.1.0" --notes-file /tmp/release-body.md
```

Release body 必须与 `CHANGELOG.md` 的 `0.1.0` 条目同源，不另写一份。

- [ ] **Step 3: 最终验收**

Run: `uv run ruff check . && uv run mypy src/btc_radar && uv run pytest -q && uv run pytest --cov=btc_radar.domain --cov-report=term -q | grep TOTAL`
Expected: ruff/mypy/pytest 全绿；领域覆盖率 ≥ 86%；静态导出测试无 skip；CI 远端 success。

- [ ] **Step 4: 写工作日志**

在 `.workbuddy-ai/memory/2026-12-04.md` 追加本次优化的结果与 commit hash。

---

## Self-Review

**Spec coverage：** §5 CI 修复 → Task 1；§6 README → Task 3；§7 工程文档/mypy/Actions → Task 2/4/5；§7 元数据/release → Task 6；§9 验收 1–7 → Task 1/3/4/5/6 各自断言。

**Step scan：** 每个测试步骤给出完整断言与精确值（12 个编号、11 锚点、160 基线、86% 覆盖率）；实现步骤只给签名与文件，不转录 README 全文或三个文档正文。

**Type consistency：** `--data-dir` 在 Task 1 定义并在同一任务使用；`tests.helpers.seed.*` 在 Task 1 产出、conftest 消费；README §5/§6 在 Task 3 定稿、Task 4 引用；CHANGELOG 0.1.0 在 Task 4 产出、Task 6 消费。

**Review Focus：** 5 条分别由 Task 1（空数据 + skip）、Task 3（编号/锚点/表格）、Task 4（交叉引用）、Task 2 + Task 5（mypy 先修后门禁）、Task 6（Release 同源）覆盖。

**Proportion：** 计划与 spec 体量相当，代码块只用于测试断言与命令，未转录文档内容。
