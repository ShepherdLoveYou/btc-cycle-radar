"""分层纯净性：领域层与 parse 层不得 import I/O / 框架依赖。"""

from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).parents[2] / "src"
DOMAIN = SRC / "btc_radar" / "domain"
FORBIDDEN_DOMAIN = re.compile(
    r"^\s*(?:import|from)\s+(openbb_core|openbb|duckdb|httpx|aiohttp|fastapi|starlette|uvicorn)\b",
    re.MULTILINE,
)


def _python_files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)


def test_domain_has_no_forbidden_imports() -> None:
    offenders: list[str] = []
    for path in _python_files(DOMAIN):
        text = path.read_text(encoding="utf-8")
        if FORBIDDEN_DOMAIN.search(text):
            offenders.append(str(path.relative_to(SRC)))
    assert offenders == [], f"领域层出现禁止的 import: {offenders}"


def test_parse_modules_do_not_import_openbb() -> None:
    offenders: list[str] = []
    for path in _python_files(SRC):
        if path.name != "parse.py":
            continue
        text = path.read_text(encoding="utf-8")
        if re.search(r"^\s*(?:import|from)\s+openbb", text, re.MULTILINE):
            offenders.append(str(path.relative_to(SRC)))
    assert offenders == []


def test_domain_has_no_network_calls() -> None:
    for path in _python_files(DOMAIN):
        text = path.read_text(encoding="utf-8")
        assert "requests." not in text
        assert "urlopen" not in text
