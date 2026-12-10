# Stage 1: Build React + Vite production SPA bundle
FROM node:20-alpine AS frontend-builder

WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python 3.13 + uv runtime serving FastAPI & compiled SPA
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

RUN pip install --no-cache-dir uv

# Copy package manifests & source first for layer caching (editable workspace keeps _REPO_ROOT=/app)
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN uv sync --frozen --no-dev

# Copy committed datasets, CLI scripts, and compiled frontend bundle
COPY data/ ./data/
COPY scripts/ ./scripts/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

# Verify SPA bundle & FastAPI startup path at build time, and drop privileges cleanly
RUN .venv/bin/python -c "from veritas.api.app import _DEFAULT_FRONTEND_DIST, create_app; assert (_DEFAULT_FRONTEND_DIST / 'index.html').is_file(); create_app()" \
    && useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/.cache \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8080

CMD ["sh", "-c", ".venv/bin/uvicorn veritas.api.app:app --host 0.0.0.0 --port ${PORT:-8080}"]
