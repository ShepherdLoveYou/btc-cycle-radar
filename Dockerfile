# BTC Cycle Radar — 多阶段构建（非 root、带健康检查）
# 注意：uvicorn 固定 --workers 1（DuckDB 单写者约束，架构 §4.6）

# ---------- builder ----------
FROM python:3.13-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /uvx /bin/

WORKDIR /app

# 先只拷依赖描述，最大化利用缓存
COPY pyproject.toml uv.lock* README.md ./
COPY src ./src

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --no-dev --no-editable

# ---------- runtime ----------
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    DATA_DIR=/app/data

RUN groupadd --system --gid 10001 radar \
    && useradd --system --uid 10001 --gid radar --home /app radar \
    && mkdir -p /app/data && chown -R radar:radar /app

WORKDIR /app

COPY --from=builder --chown=radar:radar /app/.venv /app/.venv
COPY --chown=radar:radar src /app/src
COPY --chown=radar:radar templates /app/templates
COPY --chown=radar:radar static /app/static
COPY --chown=radar:radar config /app/config
COPY --chown=radar:radar README.md LICENSE NOTICE ./
COPY --chown=radar:radar .env.example ./

USER radar

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3).status == 200 else 1)"

CMD ["uvicorn", "btc_radar.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
