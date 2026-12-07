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

## 5. 依赖安全告警 / Dependency security alerts

本仓库已启用 Dependabot alerts 与 security updates（`security_and_analysis.dependabot_security_updates` 为 `enabled`）。

GitHub 自 2026 年 4 月起为 dependency graph 增加了基于 Dependabot 的 Python 解析，覆盖 pip、`uv`、Poetry 等主流包管理器（见 [changelog 2026-04-23](https://github.blog/changelog/2026-04-23-dependabot-graphs-for-python/)），因此 `uv.lock` 中的依赖会被解析并参与漏洞匹配。需要注意一个容易误解的呈现细节：这类告警在 GitHub 上显示为 **`pip` 生态** + `manifest_path: uv.lock`，而不是一个独立的 `uv` 生态。看到 `pip` 字样不必怀疑扫错了文件——它扫的正是 `uv.lock`。

依赖版本更新由 `.github/dependabot.yml` 的 `uv` 生态每周驱动（minor + patch 合组，major 单独开 PR），同时维护 `pyproject.toml` 与 `uv.lock`，使依赖保持在较新版本、缩短暴露窗口。

安全告警会自动触发修复 PR。若修复版本超出当前约束，它会同时放宽 `pyproject.toml` 中的上界并更新 `uv.lock`；若修复版本已落在约束内，则只更新 `uv.lock`，这是正常行为。请注意：其中可能包含**大版本升级**，合并前应人工过一遍上游 breaking changes，不要为了消掉一条告警而直接合并。

若某条 Python 依赖存在已知漏洞却收不到告警，优先检查仓库 **Settings → Code security** 中 Dependency graph 与 Dependabot alerts 的开关，而不是假定「这个生态不支持」。已知依赖漏洞也可按第 1 节渠道报告，我们会人工评估并发布修复。

This repository has Dependabot alerts and security updates enabled
(`security_and_analysis.dependabot_security_updates` is `enabled`).

Since April 2026 GitHub's dependency graph resolves Python dependencies through a Dependabot-based
job covering the major package managers — pip, `uv`, and Poetry
(see the [2026-04-23 changelog](https://github.blog/changelog/2026-04-23-dependabot-graphs-for-python/)) —
so dependencies in `uv.lock` are resolved and matched against advisories. One detail is easy to
misread: on GitHub such alerts appear under the **`pip` ecosystem** with `manifest_path: uv.lock`,
not as a separate `uv` ecosystem. Seeing `pip` there does not mean the wrong file is being scanned —
that is exactly `uv.lock`.

Version updates are driven weekly by the `uv` ecosystem in `.github/dependabot.yml` (minor + patch
grouped, majors as separate PRs), maintaining both `pyproject.toml` and `uv.lock` so dependencies
stay current and the exposure window stays short.

Security alerts automatically open fix PRs. When the patched version falls outside the current
constraint, the PR widens the bound in `pyproject.toml` and updates `uv.lock` together; when it
already satisfies the constraint, only `uv.lock` changes, which is expected. Note that some of them
are **major version bumps**: review upstream breaking changes before merging rather than merging
just to clear an alert.

If a Python dependency has a known advisory but no alert appears, check **Settings → Code security**
for the Dependency graph and Dependabot alerts toggles before assuming the ecosystem is unsupported.
Known dependency vulnerabilities can also be reported through section 1 and we will assess and patch
them manually.
