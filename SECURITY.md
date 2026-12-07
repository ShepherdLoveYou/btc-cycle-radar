# 安全策略 / Security Policy

我们认真对待任何可能影响本仓库、部署实例或上游凭证的问题。

We take seriously any issue that could affect this repository, deployed instances, or upstream credentials.

## 1. 报告渠道 / Reporting a vulnerability

请通过 GitHub 的 **Security Advisory → Report a vulnerability** 私下报告，不要开公开 Issue：

Please report privately via **Security Advisory → Report a vulnerability** on GitHub; do **not** open a public issue:

<https://github.com/ShepherdLoveYou/btc-cycle-radar/security/advisories/new>

为便于复现，请附上影响版本、触发步骤、期望与实际行为，以及（如适用）最小 PoC。我们会在收到后 7 天内确认，并在修复发布后与你协调披露时间。

Include the affected version, reproduction steps, expected vs actual behaviour, and a minimal PoC if applicable. We aim to acknowledge within 7 days and will coordinate disclosure timing with you once a fix is released.

## 2. 支持范围 / Supported versions

| 版本 / Version | 是否接受安全修复 / Supported |
|---|---|
| `0.1.x` | ✅ 是 / Yes |
| `< 0.1` | ❌ 否（实验期快照）/ No (pre-release snapshots) |

只有从 `main` 构建的最新版本会收到安全修复；请尽快升级。

Only the latest release built from `main` receives security fixes; please upgrade promptly.

## 3. 密钥处理 / Secret handling

- 本项目把 `EODHD_API_KEY` / `BGEOMETRICS_API_KEY` 视为可选增强，绝不写入源码、配置模板、日志、快照 JSON 或静态产物。
- 自动化刷新用的 API key **只能**放进 GitHub Actions Secrets（仓库 Settings → Secrets and variables → Actions），由 workflow 在运行时注入环境变量；不要写进 workflow 文件本身。
- 本地开发可把 key 放在未跟踪的 `.env`（已 gitignore）；提交前用 `git status` 与 `git grep -nE "api[_-]?key"` 复查。
- 若怀疑 key 已泄露，请立即在对应服务商处轮换，并按上文渠道告知我们。

- `EODHD_API_KEY` / `BGEOMETRICS_API_KEY` are optional enhancements and are never written to source, config templates, logs, snapshot JSON, or static output.
- API keys for automated refresh belong **only** in GitHub Actions Secrets (Settings → Secrets and variables → Actions) and are injected into the process environment at runtime; never place them in workflow files.
- For local development, keep keys in an untracked `.env` (gitignored); verify with `git status` and `git grep -nE "api[_-]?key"` before committing.
- If you suspect a key leaked, rotate it at the provider immediately and notify us through the channel above.

## 4. 依赖与上游 / Dependencies and upstream

依赖漏洞请同样按第 1 节报告；上游 OpenBB / BGeometrics / EODHD 的问题请直接联系对应服务商，同时抄送我们一份以便评估降级链影响。

Report dependency vulnerabilities through section 1 as well. Issues in upstream OpenBB / BGeometrics / EODHD should go to those providers directly, with a copy to us so we can assess fallback-chain impact.

## 5. 依赖安全告警的已知限制 / Known limitations of dependency security alerts

**结论先行：本仓库的 Dependabot security updates 显示为 enabled，但 Python 依赖目前不会产生漏洞告警。请不要把「已开启」理解为「已覆盖」。**

**Bottom line: Dependabot security updates are marked *enabled* on this repository, yet Python dependencies currently produce **no** vulnerability alerts. Do not read "enabled" as "covered".**

- **原因**：GitHub 的 dependency graph 目前不解析 `uv.lock`，无法把本项目的 Python 依赖解析成可匹配 advisory 的依赖树。因此 Dependabot 的 security updates 虽然开关为 enabled，但对这些依赖不会开出任何告警或修复 PR（上游 tracking：`dependabot-core` issue #11913，尚未关闭）。
- **Cause**: GitHub's dependency graph does not currently parse `uv.lock`, so the project's Python dependencies cannot be resolved into a dependency tree that advisories can be matched against. Dependabot security updates therefore stay *enabled* without ever raising an alert or opening a fix PR for them (upstream tracking: `dependabot-core` issue #11913, still open).

- **当前缓解措施**（两层，均已在 CI 中常态运行）：
  1. **Dependabot 版本更新**：`.github/dependabot.yml` 用 `uv` 生态每周跟进 `pyproject.toml` 与 `uv.lock`（minor + patch 合组，major 单独开 PR），使依赖保持在较新版本，缩短暴露窗口。
  2. **CI 门禁**：每次 push / PR 都跑 `ruff check`、`mypy src/btc_radar`、`pytest`（174 个用例，默认断网、不需要任何 API key），并额外跑 `gitleaks` 密钥扫描与 CodeQL 静态分析。升级导致的破坏性变更会在合并前被拦住，而不是等漏洞告警。
- **Current mitigations** (two layers, both always on in CI):
  1. **Dependabot version updates**: `.github/dependabot.yml` uses the `uv` ecosystem to track `pyproject.toml` and `uv.lock` weekly (minor + patch grouped, majors as separate PRs), keeping dependencies fresh and shortening the exposure window.
  2. **CI gates**: every push / PR runs `ruff check`, `mypy src/btc_radar`, and `pytest` (174 cases, offline by default, no API key needed), plus `gitleaks` secret scanning and CodeQL static analysis. Breaking upgrades are caught before merge rather than after an advisory lands.

- **若需要真正的漏洞告警**：可将锁定的依赖导出为 `requirements.txt`（例如 `uv export --format requirements.txt --no-hashes -o requirements.txt`，已在本地实测可用）并提交，供 dependency graph 按 `pip` 生态解析。这会引入一份需要与 `uv.lock` 保持同步的派生文件，属于**已知取舍**，尚未实施；如社区有需求，欢迎按第 1 节之外的普通 Issue 讨论。
- **If you need real vulnerability alerts**: export the pinned dependency set to `requirements.txt` (e.g. `uv export --format requirements.txt --no-hashes -o requirements.txt`, verified working locally) and commit it, so the dependency graph can resolve it under the `pip` ecosystem. That introduces a derived file that must be kept in sync with `uv.lock` — a **known trade-off** we have not adopted. If you need it, feel free to raise a regular issue to discuss.

- **影响范围**：本限制只影响「自动漏洞告警」这一层；它**不**影响版本更新、CI 门禁、密钥扫描与 CodeQL。已知依赖漏洞仍可按第 1 节渠道报告，我们会人工评估并发布修复。
- **Scope**: this limitation affects only the *automated vulnerability alerting* layer. It does **not** affect version updates, CI gates, secret scanning, or CodeQL. Known dependency vulnerabilities can still be reported through section 1 and we will assess and patch them manually.
