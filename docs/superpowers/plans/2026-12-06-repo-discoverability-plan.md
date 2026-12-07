# 仓库曝光与长期维护配置 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把仓库从「工程合格」补成「可被发现、可被贡献、可长期自动维护」。

**Architecture:** 全部改动集中在仓库元数据与 `.github/` 配置，不触碰应用代码。文件类改动可测试（YAML 解析、文件存在、badge 数值、gitattributes 生效）；远端设置通过 `gh` 一次性执行并回读校验。

**Tech Stack:** GitHub Actions · CodeQL · Dependabot · `gh` CLI · Contributor Covenant 2.1 · Playwright（分享卡）

**Spec:** `docs/superpowers/specs/2026-12-06-repo-discoverability-design.md`

## Global Constraints

- 不改业务代码、测试、API、CI 既有步骤。
- 新增 action ref 必须真实存在，逐个 `git ls-remote --tags` 验证。
- 分支 ruleset 必须保留 admin bypass，不得挡住维护者直推。
- CODE_OF_CONDUCT 不编造联系邮箱。
- 所有新增 YAML 通过 `yaml.safe_load`。
- 不打印、不提交任何密钥。
- badge 由 `tests-160+` 改为 `tests-165`。

## Review Focus

1. **无效 action ref**：CodeQL workflow 若引用不存在的 tag，首跑即红——Task 2 要求逐个验证 tag。
2. **分支保护锁死维护者**：ruleset 若没配 bypass，维护者无法直推 main——Task 3 必须回读 `bypass_actors`。
3. **社区健康度未达标**：文件建了但 GitHub 不识别（如 Issue 模板语法错误）仍算缺失——Task 1 用 API 回读 `health_percentage`。
4. **gitattributes 未生效**：规则写错不会报错，只是无效——Task 1 用 `git check-attr` 验证。
5. **Dependabot 配置无效**：`dependabot.yml` 语法错会导致整个 Dependabot 静默停摆——Task 1 用 API 回读配置。

---

### Task 1: 仓库配置文件

**Files:**
- Create: `.gitattributes`、`.github/dependabot.yml`、`CODE_OF_CONDUCT.md`
- Create: `.github/ISSUE_TEMPLATE/bug_report.yml`、`feature_request.yml`、`config.yml`
- Create: `.github/pull_request_template.md`
- Modify: `README.md`（badge 160+ → 165）
- Test: `tests/integration/test_repo_config_contract.py`

**Interfaces:**
- Produces: 供 Task 3 的 community profile 检查消费。

- [ ] **Step 1: 写失败测试**

```python
# tests/integration/test_repo_config_contract.py
from pathlib import Path
import yaml

ROOT = Path(".")


def test_gitattributes_sets_lf():
    text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "* text=auto eol=lf" in text
    assert "*.png binary" in text


def test_dependabot_config_is_valid():
    data = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text(encoding="utf-8"))
    assert data["version"] == 2
    ecosystems = {u["package-ecosystem"] for u in data["updates"]}
    assert {"pip", "github-actions"} <= ecosystems


def test_issue_templates_and_pr_template_exist():
    base = ROOT / ".github"
    assert (base / "ISSUE_TEMPLATE/bug_report.yml").is_file()
    assert (base / "ISSUE_TEMPLATE/feature_request.yml").is_file()
    assert (base / "ISSUE_TEMPLATE/config.yml").is_file()
    assert (base / "pull_request_template.md").is_file()
    for name in ("bug_report.yml", "feature_request.yml", "config.yml"):
        yaml.safe_load((base / "ISSUE_TEMPLATE" / name).read_text(encoding="utf-8"))


def test_readme_badge_matches_test_count():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "tests-165" in text
    assert "tests-160%2B" not in text
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run pytest tests/integration/test_repo_config_contract.py -q`
Expected: FAIL（文件不存在）

- [ ] **Step 3: 写文件**

- `.gitattributes`：`* text=auto eol=lf`、`*.png binary`、`*.jpg binary`、`*.duckdb binary`。
- `.github/dependabot.yml`：version 2；`pip`（weekly，分组 minor+patch）、`github-actions`（weekly）。
- `CODE_OF_CONDUCT.md`：Contributor Covenant 2.1 全文，联系方式写「通过 GitHub Issue 或 Security Advisory 联系维护者」。
- Issue 模板：bug_report 含环境/复现/期望/实际/日志；feature_request 含问题/方案/替代方案；config.yml 关闭空白 Issue 并引导 Discussions。
- PR 模板：改动说明、测试证据、是否影响 API/静态导出、ruff/mypy/pytest 清单。
- README badge 改 `tests-165`。

- [ ] **Step 4: 跑测试确认通过**

Run: `uv run pytest tests/integration/test_repo_config_contract.py -q`
Expected: PASS

- [ ] **Step 5: 验证 gitattributes 生效**

Run: `git check-attr eol README.md`
Expected: `README.md: eol: lf`

- [ ] **Step 6: 提交**

```bash
git add .gitattributes .github CODE_OF_CONDUCT.md README.md tests/integration/test_repo_config_contract.py
git commit -m "chore(repo): add contribution templates and maintenance config"
```

---

### Task 2: CodeQL workflow

**Files:**
- Create: `.github/workflows/codeql.yml`

**Interfaces:**
- Consumes: 无。
- Produces: 供 Task 3 回读 CodeQL 首跑结果。

- [ ] **Step 1: 验证 action ref 真实存在**

Run: `git ls-remote --tags https://github.com/github/codeql-action.git "refs/tags/v3*" | tail -3`
Expected: 有 `v3.x.y` 输出；把选定的精确 tag 记下来（不得使用不存在的浮点 tag）。

- [ ] **Step 2: 写 workflow**

`on: push`（main）+ `pull_request`（main）+ `schedule`（每周一 03:00 UTC）；`permissions: security-events: write, contents: read`；job 用 matrix `language: [python]`，步骤：checkout → 用上一步验证过的精确 tag 的 `github/codeql-action/init@...` → `autobuild` → `analyze`。

- [ ] **Step 3: 语法与 ref 校验**

Run: `python -c "import yaml;yaml.safe_load(open('.github/workflows/codeql.yml',encoding='utf-8'));print('YAML OK')" && grep -o 'github/codeql-action/[a-z]*@[^ ]*' .github/workflows/codeql.yml`
Expected: `YAML OK` + 两个 ref 均为 Step 1 验证过的精确 tag。

- [ ] **Step 4: 提交**

```bash
git add .github/workflows/codeql.yml
git commit -m "ci: add CodeQL analysis for python"
```

---

### Task 3: 远端仓库设置与发布

**Files:** 无（远端状态）

**Interfaces:**
- Consumes: Task 1/2 的文件已推送。
- Produces: 社区健康度 100%、ruleset、Discussions、social preview。

- [ ] **Step 1: 推送并等 CI/CodeQL**

```bash
git push origin main
gh run list --repo ShepherdLoveYou/btc-cycle-radar --limit 5
```
Expected: CI success；CodeQL 首次运行 success（若失败，读日志修 workflow，最多 1 次）。

- [ ] **Step 2: 门面设置**

```bash
gh repo edit ShepherdLoveYou/btc-cycle-radar --homepage "https://shepherdloveyou.github.io/btc-cycle-radar/" --enable-discussions --delete-branch-on-merge
gh api -X PATCH repos/ShepherdLoveYou/btc-cycle-radar -F has_wiki=false
gh api -X PUT repos/ShepherdLoveYou/btc-cycle-radar/automated-security-fixes
```

- [ ] **Step 3: Social preview**

用 Playwright 生成 1280×640 PNG（左侧项目名 + 一句话，右侧首屏截图裁切），通过 `gh api -X POST repos/.../actions/runs` 不可行——social preview 只能用网页设置上传。改为：生成图片存 `docs/assets/social-preview.png` 并提交，同时在汇报里给出「Settings → Social preview 手动上传」的一步说明（GitHub 无公开 API）。

- [ ] **Step 4: 分支 ruleset（含 admin bypass）**

```bash
gh api -X POST repos/ShepherdLoveYou/btc-cycle-radar/rulesets --input .tmp-ruleset.json
```
ruleset 内容：`target: branch`、`conditions.ref_name.include: ["refs/heads/main"]`、rules：`pull_request`（required_approving_review_count=0）+ `required_status_checks`（CI job 名）+ `non_fast_forward`；`bypass_actors`：`[{actor_id: <owner id>, actor_type: "User", bypass_mode: "always"}]`。

- [ ] **Step 5: 回读校验**

```bash
gh api repos/ShepherdLoveYou/btc-cycle-radar/community/profile --jq '.health_percentage'
gh api repos/ShepherdLoveYou/btc-cycle-radar/rulesets --jq '.[].name'
gh repo view ShepherdLoveYou/btc-cycle-radar --json homepageUrl,hasDiscussionsEnabled,hasWikiEnabled
gh api repos/ShepherdLoveYou/btc-cycle-radar --jq '.security_and_analysis.dependabot_security_updates.status'
```
Expected: `100`；ruleset 存在；homepage 为 Pages URL、discussions true、wiki false；`enabled`。

- [ ] **Step 6: 工作日志**

追加到 `.workbuddy-ai/memory/2026-12-06.md`。

---

## Self-Review

**Spec coverage：** §4.1 门面 → Task 3；§4.2 贡献门槛 → Task 1；§4.3 自动化 → Task 1 + Task 2 + Task 3；§6 验收 1–9 → Task 3 Step 5 + Task 1 测试。

**Step scan：** 测试步骤给出完整断言；配置步骤只给文件职责与关键字段，不转录模板全文。

**Type consistency：** `test_repo_config_contract.py` 的文件名与 Task 1 一致；CodeQL tag 在 Task 2 内部先验证后使用；ruleset 的 job 名与既有 `ci.yml` 的 `quality` job 对齐。

**Review Focus：** 5 条分别由 Task 2（action ref）、Task 3 Step 4/5（bypass）、Task 3 Step 5（health 100）、Task 1 Step 5（check-attr）、Task 1 Step 3/4（dependabot YAML）覆盖。

**Proportion：** 计划短于 spec，未转录模板正文。
