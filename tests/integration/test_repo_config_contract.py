"""仓库元数据与社区健康度配置契约测试。

这些文件不参与运行时，却直接决定仓库是否「可被贡献」：
模板语法错一处，GitHub 就静默当作缺失；gitattributes 规则写错则完全不生效
且没有任何报错。因此这里对每个文件做结构性断言。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import yaml

ROOT = Path(".")

BINARY_PATTERNS = (
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.ico",
    "*.webp",
    "*.woff",
    "*.woff2",
    "*.duckdb",
    "*.duckdb.wal",
    "*.parquet",
)


def _parse_gitattributes(text: str) -> dict[str, list[str]]:
    """把 .gitattributes 解析成 {pattern: [attribute, ...]}。

    不能用子串匹配：`*.duckdb binaryx` 含有 `*.duckdb binary` 子串，但
    `binaryx` 不是合法属性名，git 会静默忽略整条规则——正是本测试要拦住的
    「写了但完全不生效」故障。因此必须按空白切分成精确 token 再比对。
    """
    rules: dict[str, list[str]] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        pattern, *attributes = line.split()
        rules[pattern] = attributes
    return rules


def test_gitattributes_sets_lf() -> None:
    """文本一律 LF、二进制声明为 binary，且 vendored 范围不误伤自研前端。

    三类故障 git 全都不会报错：属性名拼错、规则写错、范围划错。所以这里逐条
    按精确 token 校验，而不是做子串包含判断。
    """
    rules = _parse_gitattributes((ROOT / ".gitattributes").read_text(encoding="utf-8"))

    assert rules.get("*") == ["text=auto", "eol=lf"], (
        f"全局规则必须精确为 `* text=auto eol=lf`，实际 {rules.get('*')}"
    )
    for pattern in BINARY_PATTERNS:
        assert rules.get(pattern) == ["binary"], (
            f"`{pattern}` 必须精确声明 `binary`（属性名写错 git 会静默忽略），"
            f"实际 {rules.get(pattern)}"
        )

    # 只能把真正的第三方资源标成 vendored。`static/js/*.js`（约 1.4k 行）与
    # `static/css/styles.css`（约 1.4k 行）是本仓库手写源码，唯一 vendored 的是
    # `static/vendor/` 下的 Lightweight Charts。一旦写回 `static/** linguist-vendored`，
    # 这 2.8k 行自研前端会被 GitHub 语言统计剔除，仓库看起来像纯 Python ——
    # 而 git 对此不会报任何错，所以必须靠断言锁住。
    assert rules.get("static/vendor/**") == ["linguist-vendored"], (
        "static/vendor/** 必须标为 linguist-vendored，"
        f"实际 {rules.get('static/vendor/**')}"
    )
    assert "linguist-vendored" not in rules.get("static/**", []), (
        "不能把整个 static/ 标成 vendored：static/js 与 static/css 是自研源码，"
        "标了会让仓库语言占比丢掉 2.8k 行前端代码"
    )


def test_dependabot_config_is_valid() -> None:
    """Dependabot 配置语法错会导致整个依赖更新静默停摆。

    同时锁死 Python 依赖必须走 uv 生态：pip 生态只改 pyproject.toml、不更新
    uv.lock，而 CI 跑 `uv sync --frozen`，它提的 PR 会因 lock 与 manifest 不同步
    而直接红。这条断言把「有人手滑改回 pip」挡在合并前。
    """
    data = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text(encoding="utf-8"))
    assert data["version"] == 2
    ecosystems = [u["package-ecosystem"] for u in data["updates"]]
    assert {"uv", "github-actions"} <= set(ecosystems)
    assert "pip" not in ecosystems, (
        f"不能再用 pip 生态（不更新 uv.lock，会打断 `uv sync --frozen`）：{ecosystems}"
    )
    for update in data["updates"]:
        assert update["schedule"]["interval"] == "weekly"


def test_dependabot_groups_minor_and_patch() -> None:
    """uv 的 minor+patch 必须合组，否则每周噪音 PR 会淹没维护者。"""
    data = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text(encoding="utf-8"))
    uv_update = next(u for u in data["updates"] if u["package-ecosystem"] == "uv")
    groups = uv_update["groups"]
    update_types = {
        t for group in groups.values() for t in group.get("update-types", [])
    }
    assert {"minor", "patch"} <= update_types


def test_issue_templates_and_pr_template_exist() -> None:
    """三个模板文件存在，且 YAML 能被解析（GitHub 解析失败即视为缺失）。"""
    base = ROOT / ".github"
    assert (base / "ISSUE_TEMPLATE/bug_report.yml").is_file()
    assert (base / "ISSUE_TEMPLATE/feature_request.yml").is_file()
    assert (base / "ISSUE_TEMPLATE/config.yml").is_file()
    assert (base / "pull_request_template.md").is_file()
    for name in ("bug_report.yml", "feature_request.yml", "config.yml"):
        yaml.safe_load((base / "ISSUE_TEMPLATE" / name).read_text(encoding="utf-8"))


def test_blank_issues_disabled_and_discussions_linked() -> None:
    """空白 Issue 关闭，且 config.yml 提供 Discussions 入口。"""
    data = yaml.safe_load(
        (ROOT / ".github/ISSUE_TEMPLATE/config.yml").read_text(encoding="utf-8")
    )
    assert data["blank_issues_enabled"] is False
    urls = [link["url"] for link in data.get("contact_links", [])]
    assert any("/discussions" in url for url in urls)


def test_bug_report_asks_for_environment_and_repro() -> None:
    """缺陷模板必须收集环境与复现步骤，否则工单无法定位。"""
    data = yaml.safe_load(
        (ROOT / ".github/ISSUE_TEMPLATE/bug_report.yml").read_text(encoding="utf-8")
    )
    field_ids = {item.get("id") for item in data["body"] if item.get("id")}
    assert {"version", "os", "steps", "expected", "actual"} <= field_ids


def test_code_of_conduct_is_contributor_covenant_21() -> None:
    """行为准则用 Contributor Covenant 2.1，且不编造联系邮箱。"""
    text = (ROOT / "CODE_OF_CONDUCT.md").read_text(encoding="utf-8")
    assert "Contributor Covenant" in text
    assert "version 2.1" in text
    assert "@" not in text.split("## Attribution")[0].replace("@ ", ""), (
        "行为准则正文不应包含邮箱地址"
    )


def _count_test_functions() -> int:
    """统计 tests/ 下 `test_*` 函数个数。

    `pytest.mark.parametrize` 会把一个函数展开成多个用例，所以真实用例数
    **大于等于**本函数返回值。拿它当徽章数值的下界，既不依赖跑一遍 pytest
    （递归调用 pytest 太慢），又能拦住「徽章长期低报」这类漂移。
    """
    total = 0
    for path in sorted((ROOT / "tests").rglob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        total += sum(
            1
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("test_")
        )
    return total


def test_readme_badge_matches_test_count() -> None:
    """README 徽章必须反映真实测试数，不能停留在模糊的 160+ 或低报。

    徽章链接指向 CI，而 CI 跑的是全量 pytest；徽章数字低于实际用例数就是
    对外虚报（读者点进去会看到更多测试）。
    """
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "tests-160%2B" not in text, "徽章不应再是模糊的 160+"

    match = re.search(r"badge/tests-(\d+)", text)
    assert match is not None, "README 必须含 `badge/tests-<数字>` 形式的徽章"

    badge_count = int(match.group(1))
    lower_bound = _count_test_functions()
    assert badge_count >= lower_bound, (
        f"徽章写 {badge_count}，但 tests/ 里光测试函数就有 {lower_bound} 个"
        f"（parametrize 只会更多），徽章低报了。"
        f"请把 README 徽章改成 `uv run pytest -q` 的真实通过数。"
    )


def test_codeql_workflow_uses_pinned_real_tag() -> None:
    """CodeQL 必须用精确 tag，浮点 tag 曾导致首跑即红。"""
    text = (ROOT / ".github/workflows/codeql.yml").read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    assert data["permissions"]["security-events"] == "write"
    triggers = data[True] if True in data else data["on"]
    assert "push" in triggers
    assert "pull_request" in triggers
    assert "schedule" in triggers
    refs = [
        token.split("@", 1)[1]
        for token in text.replace("'", " ").replace('"', " ").split()
        if token.startswith("github/codeql-action/")
    ]
    assert len(refs) == 3, refs
    for ref in refs:
        # 精确版本形如 v3.39.5，禁止 v3 / v3-beta 这类浮动引用
        assert ref.count(".") == 2, ref
