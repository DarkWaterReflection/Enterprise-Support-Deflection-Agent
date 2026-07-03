# syntax=docker/dockerfile:1
# ---- Backend image: FastAPI + LangGraph agent ------------------------------
# Multi-stage: build wheels in a fat image, run from a slim one. Non-root user,
# no build toolchain in the final layer.

FROM python:3.12-slim AS builder
WORKDIR /app

# Build deps only in this stage.
RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
# Copy source so an editable/regular install resolves the packages.
COPY core ./core
COPY api ./api
COPY agent ./agent
COPY workflows ./workflows
COPY retrieval ./retrieval
COPY vectorstore ./vectorstore
COPY embeddings ./embeddings
COPY tools ./tools
COPY monitoring ./monitoring

RUN python -m pip install --upgrade pip \
    && pip install --prefix=/install .

# ---- Runtime ---------------------------------------------------------------
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000

# Non-root runtime user.
RUN useradd --create-home --uid 10001 appuser

COPY --from=builder /install /usr/local
COPY core ./core
COPY api ./api
COPY agent ./agent
COPY workflows ./workflows
COPY retrieval ./retrieval
COPY vectorstore ./vectorstore
COPY embeddings ./embeddings
COPY tools ./tools
COPY monitoring ./monitoring
COPY docs/sample_kb ./docs/sample_kb

USER appuser
EXPOSE 8000

# Render/Railway inject $PORT; default to 8000 locally.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os,urllib.request as u; u.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/health')" || exit 1

CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
