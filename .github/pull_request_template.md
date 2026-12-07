<!--
感谢提交 PR。请填完下面每一项；未填写的 PR 会被要求补充后再评审。
Thanks for the PR. Fill in every section below — incomplete PRs are sent back before review.
-->

## 改动说明 / What changed

<!-- 一句话说明这个 PR 做了什么，以及为什么要做。 -->
<!-- One sentence on what this PR does and why. -->

## 关联 Issue / Related issue

<!-- 例如 Closes #123。没有关联 Issue 时说明原因。 -->
<!-- e.g. Closes #123. If there is no issue, explain why. -->

## 测试证据 / Test evidence

<!--
必填：贴出本地实际跑过的命令与结果摘要（不要只写「测试通过」）。
Required: paste the commands you actually ran and a result summary (not just "tests pass").
-->

```text
$ uv run ruff check .
$ uv run mypy src/btc_radar
$ uv run pytest -q
```

## 影响面 / Impact

- [ ] 影响 API 契约（`/api/*` 响应字段、状态码）/ Changes the API contract
- [ ] 影响静态导出（`static/` 产物结构或内容）/ Changes the static export output
- [ ] 影响指标口径或评分逻辑（需附溯源说明）/ Changes indicator math or scoring (needs traceability note)
- [ ] 仅文档 / 配置 / 测试，无运行时行为变化 / Docs, config or tests only

<!-- 若勾选了前三项之一，请说明兼容性与迁移方式。 -->
<!-- If any of the first three is checked, describe compatibility and migration. -->

## 检查清单 / Checklist

- [ ] `uv run ruff check .` 通过 / passes
- [ ] `uv run mypy src/btc_radar` 通过 / passes
- [ ] `uv run pytest -q` 全绿，且新增逻辑有对应测试 / green, new logic covered by tests
- [ ] 新增依赖已说明理由（本项目倾向零新增依赖）/ New dependencies justified (this project prefers none)
- [ ] 未提交任何密钥、`.env`、临时文件或数据快照 / No secrets, `.env`, temp files or data snapshots committed
- [ ] 文档已同步（README / CHANGELOG / CONTRIBUTING 按需）/ Docs updated where needed

## 备注 / Notes for reviewers

<!-- 需要评审者特别关注的地方、已知取舍、后续计划。 -->
<!-- Anything reviewers should focus on, known trade-offs, follow-ups. -->
