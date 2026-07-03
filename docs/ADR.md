# Engineering Decision Record (ADR)

Each decision below records the **context**, the **decision**, the **alternatives**, and the
**trade-offs**. The guiding principle throughout: prioritize reliability, transparency,
observability, and safe automation over model autonomy.

---

## ADR-001 — Orchestration: LangGraph

**Context.** The agent is a multi-step workflow with conditional routing, a durable pause for
human approval, retries, and state that must survive across HTTP requests.

**Decision.** Use **LangGraph** as an explicit state machine.

**Alternatives.** (a) A hand-rolled orchestration loop — full control but we'd reimplement
checkpointing, interrupts, and routing. (b) A linear chain (LangChain `LCEL`) — no first-class
branching or durable interrupts. (c) A generic task queue — wrong abstraction for a
conversational state machine.

**Trade-offs.** LangGraph gives us checkpointing, `interrupt()`-based HITL, conditional edges,
and graph visualization out of the box, at the cost of a dependency and its evolving API. The
graph is small and each node is a plain function, so migrating off it later is bounded.

---

## ADR-002 — API framework: FastAPI

**Decision.** **FastAPI** for the backend.

**Alternatives.** Flask (no async, no built-in validation/OpenAPI), Django REST (heavier than
needed), a Node backend (would split the Python ML stack across two languages).

**Trade-offs.** FastAPI gives Pydantic validation as the security boundary, automatic OpenAPI,
async I/O for LLM/vector calls, and a tiny footprint. Mature and boring — exactly what a
production surface should be.

---

## ADR-003 — Frontend: Next.js (App Router)

**Decision.** **Next.js 14** deployed on Vercel.

**Alternatives.** A plain SPA (Vite/React) — simpler but no server layer to hide the backend
URL / add BFF routes; SvelteKit — fine, but React has the larger ecosystem and is the portfolio
expectation.

**Trade-offs.** Next.js server routes let the browser talk to `/api/*` while the real backend
URL and any future auth stay server-side. One-click Vercel deploys. Cost: a heavier framework
than a static SPA needs, accepted for the BFF boundary and deployment story.

---

## ADR-004 — Vector database: Qdrant

**Context.** We need metadata filtering, a similarity floor, self-hosting for dev, and a
managed option for production.

**Decision.** **Qdrant.**

**Alternatives.**

| Option | Why not (here) |
|---|---|
| **ChromaDB** | Great for local prototyping, but weaker production/managed story and filtering ergonomics. |
| **Pinecone** | Fully managed and solid, but proprietary and no local/offline mode — bad for hermetic CI and self-hosting. |
| **pgvector** | Excellent if you already run Postgres; slower to iterate on pure-vector features and HNSW tuning. |

**Trade-offs.** Qdrant is open-source **and** has a managed cloud, first-class payload filtering,
fast HNSW, and a clean Python client with an in-process `:memory:` mode we reuse for tests and
offline demos. Same code path local → cloud. Cost: another service to run in production (mitigated
by Qdrant Cloud).

---

## ADR-005 — Embeddings: OpenAI `text-embedding-3-small`, with a deterministic local fallback

**Decision.** Default to **OpenAI `text-embedding-3-small`** (1536-dim); ship a **deterministic
local hash embedding** for offline/CI.

**Alternatives evaluated.**

| Model | Dim | Notes |
|---|---|---|
| **OpenAI `text-embedding-3-small`** | 1536 | Strong quality/$; no infra to run; API dependency. **Chosen default.** |
| `BAAI/bge-large-en-v1.5` | 1024 | Top open-source quality; self-hosted → no per-call cost and data stays in-house, but needs a GPU/serving stack. **Recommended for on-prem/regulated deployments.** |
| `nomic-embed-text` | 768 | Good, cheap, long-context, easy via Ollama; slightly behind BGE-large on retrieval benchmarks. |

**Trade-offs.** The small OpenAI model is the pragmatic default (quality per dollar, zero infra).
The provider is abstracted (`embeddings/base.py`) so swapping to BGE/nomic is a config change.
The local hash provider is **not semantically meaningful** — it only guarantees the pipeline runs
end-to-end offline (identical text → identical vector, non-overlapping text → near-orthogonal).
It behaves like crude lexical retrieval, which is enough to exercise the confidence gate in tests.

---

## ADR-006 — Generation model: Claude, Haiku by default

**Decision.** **Anthropic Claude**, defaulting to **`claude-haiku-4-5`**, with
**`claude-opus-4-8`** available for maximum quality.

**Rationale.** Support deflection is high-volume and latency-sensitive; Haiku 4.5 is the
cost/latency sweet spot. Structured outputs (`output_config.format` with a JSON schema) give us a
reliable `answer` + `confidence` + `used_source_indices` payload for the gate. `effort` / adaptive
thinking are used only on models that support them (Opus / Sonnet 4.6 / Fable — **not** Haiku).

**Trade-offs.** Haiku trades some reasoning depth for cost and speed; the confidence gate and RAG
grounding compensate by refusing rather than guessing. Set `ANSWER_MODEL=claude-opus-4-8` when
answer quality matters more than unit cost.

---

## ADR-007 — Anti-hallucination: multi-signal confidence gating

**Decision.** Gate answers on a **fusion of retrieval strength + coverage + LLM
self-assessment**, with a preliminary (pre-generation) and a final (post-generation) gate. Below
threshold → abstain with the exact spec message + auto-escalate.

**Alternatives.** (a) Trust the LLM alone — hallucination risk. (b) Retrieval-score threshold
only — misses cases where chunks are on-topic but don't actually answer the question. (c) LLM
self-rating only — models are overconfident.

**Trade-offs.** Fusing three signals is the most robust; it costs one extra structured field from
the model and two cheap arithmetic gates. Thresholds are centralized in `core/config.py` so the
safety posture is auditable and tunable per environment. Tuned conservatively: we accept a higher
false-abstain (escalation) rate to drive the hallucination rate toward zero.

---

## ADR-008 — Human-in-the-loop: LangGraph dynamic `interrupt()`

**Context.** Sensitive actions (money movement) must never run without explicit human approval,
and the pause must survive across separate HTTP requests.

**Decision.** Use LangGraph's **dynamic `interrupt()`** inside the `human_approval` node; resume
with **`Command(resume={"approved": ..., "note": ...})`**.

**Alternatives.** `interrupt_before=["human_approval"]` + `update_state()` — we started here and
found it **skips the node**: injecting `approved` re-evaluates the conditional edge out of
`decision` and routes straight to the responder, so the refund never executes. The dynamic
`interrupt()` pattern resumes *inside* the node and is not subject to that re-routing.

**Trade-offs.** The node must be idempotent up to the `interrupt()` call (ours is — nothing runs
before it). In exchange we get a correct, durable, standard HITL pattern. Checkpointer is
`MemorySaver` for portability; swap in `langgraph-checkpoint-postgres` for multi-replica prod with
no graph changes.

---

## ADR-009 — Tool safety: uniform policy wrapper

**Decision.** Every tool runs through `run_with_policy` — validation, hard timeout (thread-pool),
bounded retries, structured logging, and a `ToolResult` that **never raises**.

**Trade-offs.** A tiny bit of ceremony per tool in exchange for uniform reliability: a slow or
flaky backend degrades to a structured `ok=False` the agent can reason about, instead of crashing
a request.

---

## ADR-010 — Offline-first / hermetic testing

**Decision.** Every external dependency (Qdrant, embeddings, LLM) has an offline fallback, so the
full pipeline runs with **zero API keys**. CI runs entirely offline.

**Trade-offs.** A little extra code (local embedding provider, `:memory:` Qdrant, extractive
offline answer path). The payoff: deterministic, fast, free CI; a fresh clone works instantly; and
a clean seam for on-prem deployments.

---

## ADR-011 — Deployment topology

**Decision.** **Frontend on Vercel, backend on Render/Railway, vectors on Qdrant Cloud**, all
containerized (Docker) with a `docker-compose` for the full local stack.

**Trade-offs.** Managed PaaS keeps ops light and matches the "deploy publicly, not a demo" goal.
Everything is portable to a single Kubernetes cluster later; the containers don't change. See
[`DEPLOYMENT.md`](DEPLOYMENT.md).

---

## ADR-012 — Observability as a product surface

**Decision.** Persist every agent step and expose it both as Prometheus metrics and as the
**Agent Activity Panel** in the UI.

**Trade-offs.** In-memory conversation store (simple, fast, resets on restart) — acceptable for a
demo/portfolio and single-replica prod; swap for a DB-backed store for durable audit history. The
transparency is the point: a support agent that moves money must be inspectable.

---

## Future work

See [`ROADMAP.md`](ROADMAP.md). Highlights: DB-backed conversation/audit store, Postgres
checkpointer for multi-replica HITL, self-hosted BGE embeddings for on-prem, reranking (cross-
encoder) after retrieval, streaming responses, multi-turn memory, per-tenant KBs, and auth on the
approval endpoint.
