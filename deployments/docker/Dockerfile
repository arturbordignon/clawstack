# syntax=docker/dockerfile:1

FROM node:24-slim AS web
WORKDIR /src
RUN corepack enable
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY apps/web/package.json apps/web/
RUN pnpm install --frozen-lockfile --filter @clawstack/web
COPY apps/web apps/web
RUN pnpm --filter @clawstack/web exec vite build

FROM python:3.15-slim AS python
COPY --from=ghcr.io/astral-sh/uv:0.9.18 /uv /usr/local/bin/uv
# Build the virtualenv at its final path: its scripts hardcode the interpreter path.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src
COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/README.md apps/api/
COPY packages/python-sdk/pyproject.toml packages/python-sdk/README.md packages/python-sdk/
RUN uv sync --frozen --no-dev --package clawstack --no-install-workspace
COPY apps/api apps/api
RUN uv sync --frozen --no-dev --package clawstack --no-editable

FROM python:3.15-slim
RUN useradd --system --uid 10001 --home-dir /data clawstack \
    && mkdir -p /data && chown clawstack /data
COPY --from=python /app/.venv /app/.venv
COPY --from=web /src/apps/web/dist /app/web
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    CLAWSTACK_SERVER__HOST=0.0.0.0 \
    CLAWSTACK_SERVER__WEB_DIST_PATH=/app/web \
    CLAWSTACK_STORAGE__PATH=/data \
    CLAWSTACK_LOGGING__FORMAT=json
USER clawstack
WORKDIR /data
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
CMD ["clawstack", "serve", "--migrate"]
