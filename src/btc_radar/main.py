"""uvicorn 入口：`uvicorn btc_radar.main:app --workers 1`。

注意：DuckDB 是单写者，**必须** `--workers 1`（架构 §4.6）。
"""

from __future__ import annotations

import uvicorn

from btc_radar.api.app import create_app

app = create_app()


def main() -> None:  # pragma: no cover — 本地调试入口
    uvicorn.run(
        "btc_radar.main:app",
        host="127.0.0.1",
        port=8000,
        workers=1,
        log_config=None,
    )


if __name__ == "__main__":  # pragma: no cover
    main()
