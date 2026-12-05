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
