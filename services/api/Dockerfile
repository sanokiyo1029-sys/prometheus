FROM ghcr.io/astral-sh/uv:0.12.23 AS uv
FROM python:3.13-slim
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
ENV PATH="/app/.venv/bin:$PATH"
COPY alembic.ini ./
COPY alembic alembic
COPY app app
