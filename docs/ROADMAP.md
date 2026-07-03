# Implementation Roadmap

Status of the current build, then where it goes next. The current release is a fully working,
offline-capable, deployable system; the roadmap hardens it for scale and multi-tenant production.

---

## ✅ Shipped (v0.1)

- Ingestion pipeline: parse (md/pdf/html/txt) → clean → metadata → token/section-aware chunking.
- Qdrant vector store with in-process `:memory:` mode; filtered similarity search + score floor.
- RAG retrieval with numbered citations; Precision@K / Recall@K eval in CI.
- **Multi-signal confidence gate** (retrieval + coverage + LLM self-assessment); abstain →
  auto-escalate with the exact spec message.
- LangGraph agent: planner, retriever, tool executor, decision, human approval, responder,
  termination — with checkpointing and Mermaid visualization.
- Five tools with validation/timeout/retry/logging that never crash a request.
- **Human-in-the-loop** via dynamic `interrupt()` + `Command(resume=...)`; durable pause/resume.
- FastAPI surface (`/chat /approve /ingest /health /metrics /metrics/roi /conversation /workflow`)
  with validation, rate limiting, injection flagging, error sanitization, OpenAPI.
- Observability: structured logs, conversation/event store, Prometheus metrics, cost model, KPI
  snapshot, ROI calculator.
- Next.js frontend: chat + Agent Activity Panel.
- Offline-first everywhere → hermetic CI (ruff, mypy, pytest, Docker build) with zero keys.
- Docker + docker-compose; deployment guide for Vercel + Render/Railway + Qdrant Cloud.

---

## 🔜 Near-term (v0.2) — production hardening

| Item | Why |
|---|---|
| **Postgres checkpointer** (`langgraph-checkpoint-postgres`) | Paused approvals shared across replicas; survive restarts. |
| **DB-backed conversation/audit store** | Durable, queryable audit history (money-moving agent must be inspectable long-term). |
| **Auth on `/approve` (and `/ingest`)** | Only authorized humans approve refunds; role-based. |
| **Streaming responses** (SSE) | Lower perceived latency in the chat UI. |
| **Reranking** (cross-encoder after retrieval) | Higher Precision@K before the gate. |
| **Idempotency keys** on refunds | Prevent double-refund on ret/replay. |

## 🔭 Mid-term (v0.3) — quality & scale

- **Self-hosted BGE-large embeddings** path for on-prem/regulated deployments (no data egress).
- **Hybrid retrieval** (BM25 + dense) with fusion for better recall on rare terms.
- **Multi-turn memory** / conversation summarization for long sessions.
- **Per-tenant knowledge bases** (collection-per-tenant + metadata isolation).
- **Feedback loop**: thumbs up/down on answers → labeled data → threshold + prompt tuning.
- **Eval harness expansion**: adversarial / hallucination-bait set tracked over time in CI.

## 🌅 Longer-term (v1.0) — platform

- **Live tool integrations** (Shopify / Stripe / Zendesk) behind the existing tool interface.
- **Analytics dashboard** (Grafana) on the Prometheus metrics + ROI over time.
- **Canary + A/B** on model/threshold changes with automatic rollback on KPI regression.
- **Guardrail model** as an extra pre-send check on any customer-facing text.
- **Fine-tuned / distilled** small model for the highest-volume intents to cut cost further.

---

## Known limitations (current)

- In-memory conversation store and `MemorySaver` checkpointer reset on restart and are
  single-replica (see v0.2).
- The local hash embedding is for offline/CI only — **not** semantically meaningful; production
  must use OpenAI or a self-hosted model.
- The commerce backend is a deterministic mock; wire real systems via the tool interface.
- `/approve` is currently unauthenticated (demo posture) — add auth before real money movement.
