"""P0-01：首轮采集后台化，页面就绪不得被上游拉数阻塞。"""

from __future__ import annotations

import asyncio
import threading
import time

from fastapi.testclient import TestClient

from btc_radar.api.app import create_app
from btc_radar.config import Settings


async def test_startup_returns_before_background_ingest_finishes(tmp_path, monkeypatch) -> None:
    started = threading.Event()
    release = threading.Event()

    async def slow_ingest(*_args: object, **_kwargs: object) -> None:
        started.set()
        await asyncio.to_thread(release.wait)

    monkeypatch.setattr("btc_radar.api.app.run_ingest", slow_ingest)

    settings = Settings(data_dir=tmp_path, enable_ingest=True)
    app = create_app(settings=settings)

    clock = time.perf_counter()
    with TestClient(app) as client:
        assert time.perf_counter() - clock < 2.0, "startup 被后台 ingest 阻塞"
        assert started.is_set(), "后台 ingest 未启动"

        assert client.get("/healthz").status_code == 200
        assert client.get("/").status_code == 200
        # 数据未就绪时 snapshot 返回 503 空态，页面本身已可访问
        assert client.get("/api/v1/snapshot").status_code == 503
        # 退出前放行后台任务，避免 shutdown 等待被阻塞的线程
        release.set()

    assert started.is_set()
