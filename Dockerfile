# ---- Stage 1: Build React + Vite Frontend ----
FROM node:20-alpine AS frontend-builder
WORKDIR /build
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- Stage 2: FastAPI Runtime (serves API + built SPA from single origin) ----
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY eval/ ./eval/
COPY docs/ ./docs/
COPY data/pilot_pack/sample_conversations.jsonl ./data/pilot_pack/sample_conversations.jsonl
COPY data/pilot_pack/ndr_events.jsonl ./data/pilot_pack/ndr_events.jsonl
COPY --from=frontend-builder /build/dist ./frontend/dist

RUN adduser --system --no-create-home --group appuser \
    && chown -R appuser:appuser /app
USER appuser

# Single worker ensures safe in-process per-tenant rate limiting & conversation locks
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
