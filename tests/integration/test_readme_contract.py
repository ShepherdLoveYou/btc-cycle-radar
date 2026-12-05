"""README 与工程文档结构契约测试。

锁定三件事：章节编号/双语标题形态、必须保留的核心信息、跨文档引用。
文档是门面，一旦编号漂移或关键表格被误删，这里会立刻失败。
"""

from __future__ import annotations

import re
from pathlib import Path

README = Path("README.md").read_text(encoding="utf-8")


def test_readme_numbered_bilingual_sections() -> None:
    """H2 必须是 `N. 中文 / English`，且恰好 0..11 共 12 个。"""
    heads = re.findall(r"^## (.+)$", README, flags=re.M)
    assert heads[0] == "0. 目录 / Contents", heads[:3]
    numbered = [h for h in heads if re.match(r"^\d+\. ", h)]
    assert len(numbered) == 12, f"expected 0..11, got {numbered}"
    for h in numbered:
        assert " / " in h, h


def test_readme_keeps_core_tables() -> None:
    """原始有效信息（10 指标表、阶段表、降级矩阵、许可证）不得丢失。"""
    for marker in ("普尔倍数", "score ≤ -1.2", "mempool → eodhd", "AGPL-3.0-only"):
        assert marker in README, marker


def test_no_chinese_only_h3() -> None:
    """所有三级标题也必须双语，杜绝纯中文小标题。"""
    assert not [
        h
        for h in re.findall(r"^### (.+)$", README, flags=re.M)
        if " / " not in h and not h.startswith("#")
    ]


def test_contributing_points_to_renumbered_sections() -> None:
    """CONTRIBUTING 必须引用新编号 §5/§6，且不得残留旧编号 §4。"""
    text = Path("CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "README §5" in text and "README §6" in text
    assert "README §4" not in text


def test_changelog_has_010_entry() -> None:
    """CHANGELOG 必须含 0.1.0 条目与此次视觉重设计字样。"""
    text = Path("CHANGELOG.md").read_text(encoding="utf-8")
    assert "0.1.0" in text
    assert "Lightweight Charts" in text
