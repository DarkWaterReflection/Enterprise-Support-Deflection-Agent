# Deployment Guide

Three deployable units: the **FastAPI backend**, the **Next.js frontend**, and a **Qdrant**
vector store. Target topology: frontend on **Vercel**, backend on **Render/Railway**, vectors on
**Qdrant Cloud**. Everything is containerized, so you can also run the whole thing on one host or
a Kubernetes cluster unchanged.

---

## 1. Local — full stack with Docker Compose

```bash
cp deployment/.env.example .env      # fill in ANTHROPIC_API_KEY, OPENAI_API_KEY (optional)
docker compose -f deployment/docker-compose.yml up --build
```

- Frontend → http://localhost:3000
- Backend  → http://localhost:8000  (OpenAPI at /docs)
- Qdrant   → http://localhost:6333

Seed the knowledge base once the backend is up:

```bash
curl -X POST http://localhost:8000/ingest -H 'content-type: application/json' -d @- <<'JSON'
{ "documents": [ {"text":"# Returns\nYou may return items within 30 days.", "filename":"returns.md", "title":"Returns"} ] }
JSON
```

## 2. Local — backend only (no Docker for the app)

```bash
docker compose -f deployment/docker-compose.yml up -d qdrant   # just the vector DB
pip install -e ".[dev]"
python -m retrieval.ingest --path ./docs/sample_kb
uvicorn api.main:app --reload --port 8000
```

**Fully offline** (no keys, no Qdrant container):

```bash
QDRANT_URL=":memory:" EMBEDDING_PROVIDER=local uvicorn api.main:app --port 8000
```

## 3. Frontend (Next.js)

```bash
cd web
npm install
API_BASE_URL=http://localhost:8000 npm run dev     # http://localhost:3000
```

The browser only ever calls the Next.js server routes under `/api/*`; those proxy to the backend
using the server-side `API_BASE_URL`, so the backend URL and any future auth stay off the client.

---

## 4. Production

### 4a. Qdrant Cloud

1. Create a cluster at cloud.qdrant.io.
2. Copy the cluster URL and API key.
3. Set on the backend: `QDRANT_URL=https://<cluster>.qdrant.io`, `QDRANT_API_KEY=<key>`.
4. Ingest your KB (run `retrieval.ingest` against the deployed API, or `POST /ingest`).

### 4b. Backend on Render / Railway

Both build straight from `deployment/Dockerfile`. The container binds `$PORT` (injected by the
platform) and ships a `/health` healthcheck.

**Render** (`render.yaml`-style or dashboard):

- Environment: Docker, Dockerfile path `deployment/Dockerfile`, context `.`
- Health check path: `/health`
- Env vars: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`,
  `CORS_ORIGINS=https://<your-vercel-app>.vercel.app`, `ENVIRONMENT=production`

**Railway**: New Project → Deploy from repo → set the Dockerfile path and the same env vars.

Set secrets **only** in the platform's secret manager — never commit them. `.env` is gitignored
and `.dockerignore`d.

### 4c. Frontend on Vercel

1. Import the repo; set the project root to `web/`.
2. Env var: `API_BASE_URL=https://<your-backend>.onrender.com`.
3. Deploy. Vercel auto-builds on every push to `main`.

Update the backend's `CORS_ORIGINS` to the Vercel domain.

---

## 5. Configuration reference

All backend config is environment-driven (`core/config.py`). See `deployment/.env.example` for
the full annotated list. The safety-critical knobs:

| Var | Default | Meaning |
|---|---|---|
| `CONFIDENCE_THRESHOLD` | `0.55` | Below this combined confidence → abstain + escalate |
| `SIMILARITY_THRESHOLD` | `0.30` | Cosine floor; weaker chunks discarded before assembly |
| `RETRIEVAL_TOP_K` | `5` | Chunks retrieved per query |
| `ANSWER_MODEL` | `claude-haiku-4-5` | Generation model (`claude-opus-4-8` for max quality) |
| `REFUND_AUTO_APPROVE_UNDER` | `0.0` | Refunds strictly under this skip approval (0 = always ask) |
| `RATE_LIMIT_CHAT` | `30/minute` | Per-client `/chat` limit |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated allowed origins |

---

## 6. CI/CD

`.github/workflows/ci.yml` runs on every push/PR to `main`:

- **backend** — ruff, mypy, pytest (fully offline: `:memory:` Qdrant + local embeddings, no keys)
  with coverage.
- **frontend** — `npm ci`, lint, `next build`.
- **docker** — builds the backend image to catch Dockerfile regressions.

Deploys are handled by Render/Railway/Vercel's native Git integration (build on push to `main`).
Add a `deploy` job with the platform's deploy hook if you prefer CI-driven releases.

---

## 7. Operations

- **Health**: `GET /health` (liveness + dependency status + whether the LLM is online).
- **Metrics**: `GET /metrics` (business KPIs, JSON), `GET /metrics/prometheus` (scrape target),
  `GET /metrics/roi` (business case).
- **Audit a conversation**: `GET /conversation/{id}` returns the full step-by-step timeline.
- **Scaling to multiple replicas**: replace the in-memory `MemorySaver` checkpointer and the
  in-memory conversation store with DB-backed equivalents (Postgres) so paused approvals and
  history are shared across instances. The graph and API are unchanged.
