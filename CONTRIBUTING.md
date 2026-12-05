# 贡献指南 / Contributing

谢谢你愿意让这个雷达更准一点。本项目欢迎指标口径修正、数据源健壮性改进、测试补强与文档完善。

Thanks for making this radar a little more accurate. Indicator methodology fixes, provider robustness improvements, test coverage, and documentation are all welcome.

## 1. 开发环境 / Development setup

需要 Python 3.13 与 [uv](https://docs.astral.sh/uv/)。仓库自带 `uv.lock`，请用 `--frozen` 保证可复现：

Python 3.13 and [uv](https://docs.astral.sh/uv/) are required. The repo ships `uv.lock`; use `--frozen` for reproducibility:

```bash
uv sync --frozen --all-extras
```

复制 `.env.example` 为 `.env` 后可以留空——默认全部使用免 key 数据源。**永远不要提交 `.env`**：它已在 `.gitignore` 中，提交前用 `git status` 复查。

Copy `.env.example` to `.env` and leave it empty — the default chain uses key-free sources. **Never commit `.env`**: it is gitignored, but check `git status` before committing.

## 2. 本地检查 / Local checks

提交前四项必须全绿，和 CI 完全一致：

All four checks below must pass before you open a PR; they mirror CI exactly:

```bash
uv run ruff check .
uv run mypy src/btc_radar
uv run pytest -q
uv run pytest --cov=btc_radar.domain --cov-report=term-missing -q
```

测试默认断网、不需要任何 API key；新增用例请沿用 `tests/fixtures/` 的录制响应或 `tests/helpers/seed.py` 的合成数据，不要直连上游。

Tests run offline by default and require no API key. New cases should use recorded responses in `tests/fixtures/` or synthetic data from `tests/helpers/seed.py` rather than calling upstream services.

## 3. 新增指标与数据源 / Adding indicators and providers

- 新增指标（写纯函数 + 注册 + 权重配置 + i18n）：按 [README §5 新增指标](README.md#5-新增指标--add-an-indicator) 的三步走。
- 新增数据源（Provider Fetcher + Protocol 实现 + 降级注册 + 录制 fixture）：按 [README §6 新增数据源](README.md#6-新增数据源--add-a-provider) 的四步走。
- 两者都不应要求修改 API 路由或前端核心代码；若你发现必须改，请在 PR 里说明理由。

- New indicators (pure function + registration + weights + i18n): follow the three steps in [README §5](README.md#5-新增指标--add-an-indicator).
- New providers (Fetcher + protocol implementation + fallback registration + recorded fixtures): follow the four steps in [README §6](README.md#6-新增数据源--add-a-provider).
- Neither should require changes to API routes or frontend core code. If you think otherwise, explain it in the PR.

## 4. Commit 约定 / Commit convention

使用 Conventional Commits，中文或英文描述均可，但前缀保持英文：

Use [Conventional Commits](https://www.conventionalcommits.org/); the description may be Chinese or English, but keep the prefix in English:

```text
feat(indicators): 新增 XXX 指标
fix(ingest): 429 退避后不再重复扣配额
docs: 重排 README 双语章节
test: 静态导出测试改为临时库
ci: 加入 mypy 门禁
```

## 5. PR 检查清单 / PR checklist

- [ ] `uv run ruff check .` 通过 / passes
- [ ] `uv run mypy src/btc_radar` 零错误 / zero errors
- [ ] `uv run pytest -q` 全绿且无意外 skip / all green with no unexpected skips
- [ ] 领域层覆盖率未下降 / domain coverage not decreased
- [ ] 未提交 `.env`、`data/`、临时目录或任何密钥 / no `.env`, `data/`, temp dirs, or secrets committed
- [ ] API 契约变更已同步 Pydantic 响应模型与文档 / API contract changes reflected in response models and docs
- [ ] 新增指标/数据源已附口径说明与来源许可 / new indicators or providers include methodology and licence notes

## 6. 许可 / Licence

提交即表示你同意你的贡献以 AGPL-3.0-only 授权，且与 `LICENSE` / `NOTICE` 中的上游归属相容。

By contributing, you agree that your work is licensed under AGPL-3.0-only and is compatible with the upstream attributions in `LICENSE` / `NOTICE`.
