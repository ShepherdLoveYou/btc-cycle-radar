# 仓库曝光与长期维护配置（方案 A）

- 日期：2026-12-06
- 状态：待批准
- 范围：仓库门面、贡献门槛、维护自动化。**不改应用代码、不改 API、不加指标。**

## 1. 意图

仓库已具备可交付的工程质量（CI 绿、165 测试、mypy 门禁、v0.1.0），但对外信号不足：About 没有 Demo 链接、社区健康度 71%、Dependabot 关闭、无 Issue/PR 模板、无代码扫描。目标是同时满足「被别人用、被 star」和「自己长期维护」。

## 2. 目标 / 非目标

**目标**
- 社区健康度 71% → 100%（GitHub community profile 口径）。
- 访问者 3 秒内能从仓库跳到在线 Demo。
- 外部贡献者有明确的 Issue/PR 入口与行为准则。
- 依赖与 Actions 版本自动跟进，代码有静态安全扫描。
- 换行符不再产生噪音 diff。

**非目标**
- 不改业务代码、测试、CI 既有步骤。
- 不引入新依赖（除 CodeQL/Dependabot 的 GitHub 原生能力）。
- 不做社区运营（不发帖、不推广）。

## 3. 方案（已选 A：一次做全）

B「分两批」只是节奏差异；C「只做自动化」忽略了 0 star 项目最缺的可发现性。A 一次完成，互不冲突。

## 4. 具体配置

### 4.1 仓库门面
| 项 | 值 |
|---|---|
| About / homepage | `https://shepherdloveyou.github.io/btc-cycle-radar/` |
| Social preview | 1280×640 PNG，取自公开站首屏 + 项目名，上传到仓库设置 |
| Discussions | 开启（Q&A / Ideas 两个分类） |
| Wiki | 关闭（无内容，避免空壳） |
| Badge | `tests-160+` 改为 `tests-165` |
| 合并后删分支 | 开启 |

### 4.2 贡献门槛
- `.github/ISSUE_TEMPLATE/bug_report.yml`：环境、复现步骤、期望/实际、日志（不含密钥）。
- `.github/ISSUE_TEMPLATE/feature_request.yml`：问题、建议方案、替代方案。
- `.github/ISSUE_TEMPLATE/config.yml`：关闭空白 Issue，引导到 Discussions。
- `.github/pull_request_template.md`：改动说明、测试证据、是否影响 API/静态导出、检查清单（ruff/mypy/pytest）。
- `CODE_OF_CONDUCT.md`：Contributor Covenant 2.1；联系方式写「通过 GitHub Issue 或 Security Advisory 联系维护者」，不编造邮箱。

### 4.3 维护自动化
- `.github/dependabot.yml`：`pip`（weekly，分组 minor/patch）+ `github-actions`（weekly）。
- `.github/workflows/codeql.yml`：Python，`push`/`pull_request`/`schedule`（每周一），`permissions: security-events: write`，用官方 `github/codeql-action`。
- 开启 Dependabot security updates（仓库 API）。
- `.gitattributes`：`* text=auto eol=lf`；`*.png binary`、`*.duckdb binary`、`*.jpg binary`。
- 分支 ruleset `main-protection`：要求 PR + CI status check；**admin bypass 保留**，维护者仍可直推；不允许 force push。

## 5. 约束

- 不打印、不提交任何密钥；CodeQL 与 Dependabot 不接触 `.env`。
- 新 workflow 的 action ref 必须是真实存在的 tag（上次 `setup-uv@v10` 的教训），逐个 `git ls-remote` 验证。
- 分支 ruleset 必须保留 admin bypass，否则会挡住维护者直推。
- CODE_OF_CONDUCT 不编造联系邮箱。
- 所有新增 YAML 通过 `yaml.safe_load`。

## 6. 验收标准

1. `community/profile.health_percentage` = 100。
2. 仓库 About 显示 Demo 链接；social preview 已上传。
3. Discussions 开启、Wiki 关闭。
4. 三个 Issue/PR 模板文件存在且 GitHub 能解析（`config.yml` 语法有效）。
5. Dependabot 配置有效（`gh api .../dependabot/alerts` 可访问；security updates 为 enabled）。
6. CodeQL workflow 首次运行 success，无高危告警。
7. `.gitattributes` 生效：`git check-attr eol README.md` → `lf`。
8. 分支 ruleset 生效且 `enforcement: active`，admin bypass 存在。
9. 既有 CI 仍为 success；165 测试不变。

## 7. 留给实现者

- Social preview 的具体构图（建议：左侧项目名 + 一句话，右侧首屏截图裁切）。
- Issue 模板字段的详略。
- Dependabot 分组策略细节（minor/patch 合并一个 PR）。
