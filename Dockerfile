FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    BUDGET_DATA_DIR=/data

WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app
COPY alembic.ini ./
RUN uv sync --frozen --no-dev

# Run as an unprivileged user. Match your host user's ID (see docker-compose.yml) so the
# bind-mounted data folder stays writable.
RUN mkdir /data && chown 1000:1000 /data
USER 1000:1000
VOLUME /data

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
    CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/', timeout=2)"

CMD ["home-budgeter", "serve", "--host", "0.0.0.0"]
