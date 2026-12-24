# Runs the AI participants. LiveKit Cloud builds this and supplies the LIVEKIT_* values.
FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY groupcall ./groupcall
RUN adduser --disabled-password --gecos "" --home /app --no-create-home --uid 10001 appuser && chown appuser /app
USER appuser
CMD ["/app/.venv/bin/python", "-m", "groupcall.main", "start"]
