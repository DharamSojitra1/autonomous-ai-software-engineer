# Application image: FastAPI backend + built React UI (served at /ui).
#
# The sandbox that runs tests is a separate image (docker/sandbox.Dockerfile). This image
# does NOT contain the Docker CLI and must NOT be given the Docker socket (that would be
# root-equivalent access to the host). Inside this container, sandbox test runs are reported
# as "not run". See docs/DEPLOYMENT.md.

# ---- Frontend build ----
FROM node:22-alpine AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- Runtime ----
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    WORKSPACE_ROOT=/app/data/workspaces \
    DATABASE_PATH=/app/data/app.db

# Paths in app/config.py and app/main.py are relative to the source tree
# (/app/backend/app -> /app/data, /app/frontend/dist), so install in editable mode.
WORKDIR /app
COPY pyproject.toml ./
COPY backend/app ./backend/app
RUN pip install -e .

COPY --from=frontend /build/frontend/dist ./frontend/dist

RUN useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/data/workspaces \
    && chown -R appuser:appuser /app/data
USER appuser
VOLUME ["/app/data"]

WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
