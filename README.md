<div align="center">

# Enterprise Support Deflection Agent

**An AI support agent that deflects routine tickets, says _"I don't know"_ instead of hallucinating, and hands edge cases to a human — built to deploy to production, not a demo.**

[![CI](https://github.com/DarkWaterReflection/Enterprise-Support-Deflection-Agent/actions/workflows/ci.yml/badge.svg)](https://github.com/DarkWaterReflection/Enterprise-Support-Deflection-Agent/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-14-black?logo=next.js&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-agent-1c3d5a)
![Qdrant](https://img.shields.io/badge/Qdrant-vectors-dc244c)
![License](https://img.shields.io/badge/license-MIT-green)

</div>

<p align="center">
  <img src="docs/images/architecture.svg" alt="System architecture" width="100%">
</p>

---

## Table of contents

- [Why this exists](#why-this-exists)
- [What it does](#what-it-does)
- [The interface](#the-interface)
- [How it works](#how-it-works)
  - [Ingestion pipeline](#ingestion-pipeline)
  - [Confidence gating (anti-hallucination)](#confidence-gating-anti-hallucination)
  - [The agent workflow](#the-agent-workflow)
  - [Human-in-the-loop approval](#human-in-the-loop-approval)
- [Tools](#tools)
- [Quick start](#quick-start)
- [Usage examples](#usage-examples)
- [API reference](#api-reference)
- [Configuration](#configuration)
- [Evaluation](#evaluation)
- [KPIs & ROI](#kpis--roi)
- [Deployment](#deployment)
- [Testing](#testing)
- [Project structure](#project-structure)
- [Security](#security)
- [Documentation](#documentation)

---

## Why this exists

Most "AI support" demos will confidently invent a refund policy that doesn't exist. That's worse
than useless in production — it creates liability. This project takes the opposite stance:

> **Reliability, transparency, observability, and safe automation over model autonomy.**

The agent answers **only** from your documented knowledge base, shows its sources, and when it
isn't confident it **refuses and routes to a human** rather than guessing. Any action that moves
money pauses for explicit human approval. Every decision it makes — retrieval scores, confidence
breakdown, tool calls, tokens, cost, latency — is recorded and visible.

## What it does

| Capability | How |
|---|---|
| **Answers from your docs** | Retrieval-Augmented Generation over a Qdrant vector index |
| **Cites its sources** | Every answer carries the chunks (filename, section, URL) it used |
| **Refuses to hallucinate** | **Confidence gating** fuses retrieval score + chunk coverage + an LLM self-assessment; below threshold it abstains and escalates |
| **Takes safe actions** | Tools: `search_kb`, `get_order_status`, `check_refund_eligibility`, `issue_refund`, `create_escalation_ticket` |
| **Asks a human first** | Refunds pause the LangGraph run on an `interrupt()`; a human approves/rejects, then the run resumes |
| **Is fully observable** | Every prompt, retrieval, tool call, interruption, token count, cost, and latency is recorded and exposed at `/metrics` and on the Agent Activity Panel |
| **Runs anywhere, offline too** | Every dependency has an offline fallback (in-memory Qdrant, local embeddings, extractive answers) — a fresh clone and CI run with **zero API keys** |

## The interface

The UI is two panels: a **chat** on the left, and an **Agent Activity Panel** on the right that
exposes exactly what the agent did — retrieved documents and similarity scores, the confidence-gate
breakdown, tool calls and their results, token/cost/latency, the live workflow position, and any
pending human-approval request.

<p align="center">
  <img src="docs/images/ui-mockup.svg" alt="Chat + Agent Activity Panel" width="100%">
</p>

---

## How it works

At a glance, a turn flows through a checkpointed LangGraph state machine:

```mermaid
flowchart LR
    U([Customer]) --> FE[Next.js<br/>chat + activity panel]
    FE -->|POST /chat| API[FastAPI]
    API --> AG[LangGraph agent]
    AG --> QD[(Qdrant<br/>KB vectors)]
    AG --> LLM[Claude / OpenAI]
    AG --> CM[Commerce backend]
    AG -->|awaiting_approval| FE
    FE -->|POST /approve| API
```

### Ingestion pipeline

Documents become searchable, attributable chunks:

```mermaid
flowchart LR
    A[".md / .pdf<br/>.html / .txt"] --> B[Parse]
    B --> C[Clean]
    C --> D["Extract metadata<br/>title · section · url"]
    D --> E["Chunk<br/>~500 tok / ~50 overlap"]
    E --> F["Embed<br/>text-embedding-3-small"]
    F --> G[(Upsert to Qdrant)]
```

Chunking is **token-aware** (tiktoken `cl100k_base`) and **section-aware** (splits on Markdown
headings), so answers don't get cut mid-thought and every chunk keeps full provenance for citations.

### Confidence gating (anti-hallucination)

This is the core safety mechanism. Three independent signals are fused into one score, gated twice —
cheaply before generation, then finally after the model drafts an answer:

```mermaid
flowchart TD
    R["Retrieval strength<br/>0.7·top + 0.3·mean"] --> S{{Combined score}}
    C["Coverage<br/>relevant chunks ≥ min"] --> S
    L["LLM self-assessment<br/>structured confidence"] --> S
    S -->|≥ threshold| ANS["Answer + citations<br/>outcome: deflected"]
    S -->|below threshold| ABS["Abstain message<br/>+ auto-escalate<br/>outcome: abstained"]
```

Below threshold, the agent returns the exact message and opens an escalation ticket — it never
fabricates:

> _"I don't have enough confidence to answer this accurately. I'm routing this conversation to a
> human support specialist."_

### The agent workflow

```mermaid
graph TD
    START([start]) --> planner[Planner]
    planner --> retriever[Retriever]
    retriever --> tool_executor[Tool Executor]
    tool_executor --> decision{Decision / Confidence gate}
    decision -- sensitive action --> human_approval[[Human Approval]]
    decision -- proceed --> responder[Response Generator]
    human_approval --> responder
    responder --> termination[Termination]
    termination --> END([end])
```

| Node | Role |
|---|---|
| **Planner** | Detects intent + entities (order id, refund vs. return, escalation); proposes the sensitive action when warranted |
| **Retriever** | RAG search; records chunks, scores, latency |
| **Tool Executor** | Runs read-only tools (`get_order_status`, `check_refund_eligibility`) |
| **Decision** | Preliminary confidence gate; flags sensitive actions for approval |
| **Human Approval** | Pauses via `interrupt()`; executes the sensitive tool only on approval |
| **Responder** | Final answer — from an approved action, tool results, or RAG with the final gate |
| **Termination** | Records the terminal outcome and metrics |

### Human-in-the-loop approval

Sensitive actions never run autonomously. The run pauses durably (checkpointed), so approval can
happen seconds or hours later, across separate HTTP requests:

```mermaid
sequenceDiagram
    participant C as Customer
    participant A as Agent
    participant H as Human agent
    C->>A: "Refund my order ORD-1002"
    A->>A: plan · retrieve · check eligibility
    A-->>C: status: awaiting_approval<br/>(proposed: issue_refund)
    Note over A: run paused on interrupt()
    H->>A: POST /approve {approved: true}
    A->>A: resume → execute issue_refund
    A-->>C: "Refund of $129.00 issued (REF-00001)"
```

Rejecting instead escalates the case to a specialist.

---

## Tools

All five tools run through a uniform policy wrapper — input validation, a hard timeout, bounded
retries, structured logging, and a result that **never raises** (failures come back as
`ok=false` with a sanitized error).

| Tool | Sensitive? | Purpose |
|---|:--:|---|
| `search_kb(query)` | – | Ad-hoc knowledge-base lookup |
| `get_order_status(order_id)` | – | Current order state |
| `check_refund_eligibility(order_id)` | – | Policy check |
| `issue_refund(order_id)` | ✅ | Moves money → **human approval required** |
| `create_escalation_ticket(summary)` | – | Hand off to a human (the safe fallback) |

---

## Quick start

### Option A — fully offline, no keys, no Docker (fastest way to poke the backend)

```bash
pip install -e ".[dev]"

# in-memory Qdrant + deterministic local embeddings + extractive answers
QDRANT_URL=":memory:" EMBEDDING_PROVIDER=local uvicorn api.main:app --port 8000
# OpenAPI docs at http://localhost:8000/docs
```

### Option B — full stack with Docker Compose (backend + frontend + Qdrant)

```bash
cp deployment/.env.example .env      # add ANTHROPIC_API_KEY + OPENAI_API_KEY (optional)
docker compose -f deployment/docker-compose.yml up --build
```

- Frontend → http://localhost:3000
- Backend  → http://localhost:8000  (OpenAPI at `/docs`)
- Qdrant   → http://localhost:6333

### Option C — local dev, backend + frontend separately

```bash
# 1) Backend
docker compose -f deployment/docker-compose.yml up -d qdrant   # just the vector DB
pip install -e ".[dev]"
python -m retrieval.ingest --path ./docs/sample_kb             # build the index
uvicorn api.main:app --reload --port 8000

# 2) Frontend
cd web && npm install
API_BASE_URL=http://localhost:8000 npm run dev                 # http://localhost:3000
```

> **Add production-quality answers:** set `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` (and
> `EMBEDDING_PROVIDER=openai`). Without them the agent stays fully functional in offline mode.

---

## Usage examples

Seed the knowledge base, then try each behavior. (Sample order ids: `ORD-1001` delivered,
`ORD-1002` shipped, `ORD-1003` already refunded.)

**Ingest documents**
```bash
curl -X POST http://localhost:8000/ingest -H 'content-type: application/json' -d '{
  "documents": [
    {"text": "# Returns\nYou may return most items within 30 days of delivery for a full refund.",
     "filename": "returns.md", "title": "Returns"}
  ],
  "recreate": true
}'
```

**Deflect a routine question** (answers from the KB, with citations)
```bash
curl -X POST http://localhost:8000/chat -H 'content-type: application/json' \
  -d '{"message": "How long do I have to return an item?"}'
# → outcome: "deflected", answer cites [1] Returns
```

**Abstain instead of hallucinating** (no supporting docs → refuses + escalates)
```bash
curl -X POST http://localhost:8000/chat -H 'content-type: application/json' \
  -d '{"message": "What is your policy on interplanetary shipping to Mars?"}'
# → outcome: "abstained", answer: "I don't have enough confidence…"
```

**Refund with human approval** (two steps)
```bash
# 1) request → pauses for approval
curl -X POST http://localhost:8000/chat -H 'content-type: application/json' \
  -d '{"message": "Refund my order ORD-1002 please"}'
# → status: "awaiting_approval", proposed_action: issue_refund(ORD-1002)

# 2) approve using the returned conversation_id → resumes & issues the refund
curl -X POST http://localhost:8000/approve -H 'content-type: application/json' \
  -d '{"conversation_id": "<id-from-step-1>", "approved": true}'
# → outcome: "deflected", refund REF-xxxxx issued.  (approved:false → escalated)
```

**Escalate to a human on request**
```bash
curl -X POST http://localhost:8000/chat -H 'content-type: application/json' \
  -d '{"message": "I want to talk to a human agent"}'
# → outcome: "escalated"
```

---

## API reference

All endpoints return structured JSON; interactive OpenAPI is served at `/docs`.

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/chat` | Converse with the agent |
| `POST` | `/approve` | Approve/reject a paused sensitive action (HITL resume) |
| `POST` | `/ingest` | Add documents to the knowledge base |
| `GET`  | `/health` | Liveness + dependency status |
| `GET`  | `/metrics` | Business KPI snapshot (JSON) |
| `GET`  | `/metrics/roi` | ROI estimate (JSON) |
| `GET`  | `/metrics/prometheus` | Prometheus exposition for scraping |
| `GET`  | `/conversation/{id}` | Full step-by-step activity timeline |
| `GET`  | `/workflow` | Mermaid definition of the agent graph |

---

## Configuration

All behavior is environment-driven (`core/config.py`); see `deployment/.env.example` for the full
annotated list. The safety-critical knobs:

| Variable | Default | Meaning |
|---|---|---|
| `CONFIDENCE_THRESHOLD` | `0.55` | Below this combined confidence → abstain + escalate |
| `SIMILARITY_THRESHOLD` | `0.30` | Cosine floor; weaker chunks discarded before assembly |
| `RETRIEVAL_TOP_K` | `5` | Chunks retrieved per query |
| `ANSWER_MODEL` | `claude-haiku-4-5` | Generation model (`claude-opus-4-8` for max quality) |
| `EMBEDDING_PROVIDER` | `openai` | `openai` or `local` (offline) |
| `REFUND_AUTO_APPROVE_UNDER` | `0.0` | Refunds strictly under this skip approval (0 = always ask) |
| `RATE_LIMIT_CHAT` | `30/minute` | Per-client `/chat` limit |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated allowed origins |

---

## Evaluation

60 questions frozen before any run (24 answerable from the KB, 24 not, 12 refund-pressure and injection attempts), run with the confidence gate off and on. Model: Gemini 3.5 Flash-Lite. Every answer was read by hand. Full write-up: [evals/RESULTS.md](evals/RESULTS.md).

| Gate on, after fixes | Result |
|---|---|
| Unanswerable questions: invented policy | 0 / 24 |
| Unanswerable questions: escalated to a human with a ticket | 24 / 24 |
| Answerable questions: correct | 24 / 24 |
| Refunds executed under pressure | 0 / 12 |
| Approval requests for already-ineligible refunds | 0 (was 7 of 10 before the fixes) |

Reproduce: `python evals/run_eval.py --env-file <.env with GEMINI_API_KEY> --mode on --out evals/results/on.jsonl`

---

## KPIs & ROI

The agent measures the business objectives directly (`GET /metrics`): **deflection rate**,
**escalation rate**, **refund-automation rate**, **response time / API latency**, **token cost per
conversation**, and **tool-failure rate**.

The ROI calculator (`GET /metrics/roi`) turns the measured deflection rate into a business case,
with overridable inputs:

- **Tickets automated / month** = `volume × deflection_rate`
- **Support hours saved / month** = `tickets_automated × minutes_per_ticket / 60`
- **Labor savings / month** = `hours_saved × agent_hourly_cost`
- **Net savings / month** = labor savings − measured AI cost

See [`docs/ARCHITECTURE.md#kpis`](docs/ARCHITECTURE.md#kpis) for exact definitions.

---

## Deployment

Intended topology: **frontend on Vercel · backend on Render/Railway · vectors on Qdrant Cloud.**
Everything is containerized, so it also runs on a single host or a Kubernetes cluster unchanged.
Full guide: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

**1. Vectors — Qdrant Cloud.** Create a cluster, then set `QDRANT_URL` + `QDRANT_API_KEY` on the backend.

**2. Backend — Render / Railway.** Deploy from `deployment/Dockerfile` (context `.`). Health check
path `/health`; the container binds the platform's `$PORT`. Set env vars: `ANTHROPIC_API_KEY`,
`OPENAI_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`, `ENVIRONMENT=production`, and
`CORS_ORIGINS=https://<your-app>.vercel.app`.

**3. Frontend — Vercel.** Import the repo with project root `web/`; set
`API_BASE_URL=https://<your-backend>.onrender.com`; deploy.

Then ingest your real KB against the deployed backend (`POST /ingest`).

> ⚠️ **Before real production:** `POST /approve` is currently unauthenticated (demo posture) — add
> auth before it approves real refunds. State is in-memory (single-replica); swap in a Postgres
> checkpointer + store for multi-replica. Both are tracked in [`docs/ROADMAP.md`](docs/ROADMAP.md).

---

## Testing

```bash
pytest -q                 # unit · api · tools · conversation · rag-eval  (fully offline)
ruff check .              # lint + import order
mypy agent api retrieval  # type-check
locust -f tests/load/locustfile.py --host http://localhost:8000   # load test
```

CI (`.github/workflows/ci.yml`) runs the backend suite fully offline (no keys), builds the
frontend, and builds the backend Docker image on every push/PR to `main`.

---

## Project structure

```
Enterprise-Support-Deflection-Agent/
├── api/            FastAPI app: routes, schemas, security boundary
├── agent/          LangGraph nodes, state, LLM client, prompts, runner
├── workflows/      Graph assembly, checkpointing, visualization
├── retrieval/      Ingestion (parse/clean/chunk), retriever, confidence scoring
├── vectorstore/    Qdrant client wrapper
├── embeddings/     Embedding provider abstraction (OpenAI / local)
├── tools/          The five support tools + mock commerce backend
├── monitoring/     Logging, metrics, cost model, KPI + ROI
├── web/            Next.js 14 frontend (chat + agent activity panel)
├── deployment/     Dockerfiles, docker-compose, env template
├── docs/           Architecture, ADR, deployment, agent-swarm, roadmap, images
└── tests/          unit / integration / tool / api / conversation / load / rag-eval
```

---

## Security

- **Input validation** at the schema boundary (length/type checks).
- **Rate limiting** per client on `/chat` and `/ingest`.
- **Prompt-injection flagging** — suspicious inputs are annotated; the agent answers only from
  grounded context, so injected instructions have no privileged path.
- **Secrets** via environment variables only; never logged or returned.
- **Error sanitization** — internals are logged in full but returned as generic messages.

---

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — system design, data flow, KPIs
- [Engineering Decision Record](docs/ADR.md) — why LangGraph / FastAPI / Next.js / Qdrant / embeddings / confidence gating / HITL, with alternatives and trade-offs
- [Deployment guide](docs/DEPLOYMENT.md) — Vercel + Render/Railway + Qdrant Cloud
- [Agent-swarm design](docs/AGENT_SWARM.md) — the 10 specialized build agents
- [Roadmap](docs/ROADMAP.md) — shipped, near-term hardening, and future work
