# Architecture

The Enterprise Support Deflection Agent is a Retrieval-Augmented Generation (RAG) support
agent that answers customer questions from a documented knowledge base, cites its sources,
**abstains rather than hallucinates**, performs a small set of safe support actions, and
routes anything it is not confident about — or anything that moves money — to a human.

The design priority order is explicit: **reliability, transparency, observability, and safe
automation over model autonomy.** Every decision the agent makes is recorded and surfaced.

---

## 1. System context

```
        ┌────────────────────────┐        HTTPS        ┌──────────────────────────────┐
        │  Next.js frontend      │  ───────────────►  │  FastAPI backend             │
        │  (Vercel)              │  ◄───────────────  │  (Render / Railway / Docker) │
        │  chat + activity panel │                    │  /chat /approve /ingest       │
        └────────────────────────┘                    │  /health /metrics /workflow   │
                                                       └───────────────┬──────────────┘
                                                                       │
                                                    ┌──────────────────┴───────────────────┐
                                                    │  LangGraph agent (state machine)      │
                                                    │  planner → retriever → tools →        │
                                                    │  decision → [human approval] →        │
                                                    │  responder → termination              │
                                                    └───┬───────────────┬───────────────┬───┘
                                                        │               │               │
                                              ┌─────────▼──┐   ┌────────▼────────┐  ┌───▼─────────┐
                                              │  Qdrant    │   │  Anthropic      │  │  Commerce   │
                                              │  vectors   │   │  Claude (LLM)   │  │  backend    │
                                              │            │   │  OpenAI (embed) │  │  (mock/OMS) │
                                              └────────────┘   └─────────────────┘  └─────────────┘
```

Every external dependency has an **offline fallback** so the whole pipeline runs with zero
API keys (in-memory Qdrant, deterministic local embeddings, extractive answer generation).
This is what CI runs against, and what a reviewer gets on a fresh clone.

---

## 2. Component map

| Package | Responsibility |
|---|---|
| `api/` | FastAPI app, request/response schemas, security boundary (validation, rate limiting, prompt-injection flagging, error sanitization) |
| `agent/` | LangGraph nodes (planner, retriever, decision, human-approval, responder, termination), agent state, LLM client, prompts, runner |
| `workflows/` | Graph assembly, checkpointing, HITL interrupt, Mermaid visualization |
| `retrieval/` | Ingestion (parse → clean → chunk → embed → index), retriever, confidence scoring |
| `vectorstore/` | Qdrant client wrapper (collection mgmt, upsert, search) |
| `embeddings/` | Provider abstraction — OpenAI or deterministic local |
| `tools/` | The five support tools with validation, timeouts, retries, structured results; mock commerce backend |
| `monitoring/` | Structured logging, in-memory conversation store, Prometheus metrics, cost model, ROI calculator |
| `web/` | Next.js frontend: chat + Agent Activity Panel |

---

## 3. Ingestion pipeline

```
file(.md/.pdf/.html/.txt) → parse → clean → extract metadata → chunk (~500 tok / ~50 overlap)
                                                                    → embed → upsert to Qdrant
```

- **Parse** (`retrieval/parsers.py`): format-specific extraction for Markdown, PDF (pypdf),
  HTML (BeautifulSoup), and plain text.
- **Clean**: whitespace normalization, boilerplate stripping.
- **Metadata**: `filename`, `title`, `section` (from Markdown headings), `source_url`,
  `last_updated`. Carried on every chunk so citations are traceable to a source.
- **Chunk** (`retrieval/chunking.py`): token-aware (tiktoken `cl100k_base`), section-aware,
  ~500-token windows with ~50-token overlap so answers don't get cut at a boundary.
- **Embed** (`embeddings/`): OpenAI `text-embedding-3-small` (1536-dim) by default.
- **Index** (`vectorstore/qdrant_store.py`): cosine-distance HNSW collection.

## 4. Retrieval

`retrieval/retriever.py` does top-K search (default K=5) with an optional metadata filter and
a cosine **similarity floor** (`SIMILARITY_THRESHOLD`) that discards weak chunks before context
assembly. Surviving chunks are assembled into a numbered context block (`[1] title — section`)
so the LLM can cite by index, and each chunk's score/provenance is returned for the activity
panel. Retrieval latency is measured and exported. Quality is guarded in CI by a labeled
Precision@K / Recall@K evaluation (`tests/test_rag_eval.py`).

## 5. Confidence gating (the anti-hallucination core)

`retrieval/confidence.py` fuses **three independent signals** into one score:

1. **Retrieval strength** — `0.7·top_score + 0.3·mean_score` of the retrieved chunks.
2. **Coverage** — how many chunks cleared the similarity floor (`MIN_RELEVANT_CHUNKS`).
3. **LLM self-assessment** — the answer model returns a structured `confidence` field.

There are two gates:

- A **preliminary** gate in the `decision` node (signals 1 + 2) — cheap, pre-generation.
- A **final** gate in the `responder` node (all three) — after the LLM has drafted an answer.

If the final combined score is below `CONFIDENCE_THRESHOLD`, the agent does **not** answer.
It returns the exact abstain message and opens an escalation ticket:

> "I don't have enough confidence to answer this accurately. I'm routing this conversation to
> a human support specialist."

Abstain → auto-escalate is the safe path and is intentionally *not* gated behind human approval.

## 6. Agent workflow (LangGraph)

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
| **Planner** | Detects intent + entities (order id, refund, escalation) via heuristics; optionally augments read-only tool calls via the LLM. Proposes the sensitive action (refund) when warranted. |
| **Retriever** | RAG search; records chunks, scores, latency. |
| **Tool Executor** | Runs **non-sensitive** read-only tools (`get_order_status`, `check_refund_eligibility`). |
| **Decision** | Preliminary confidence gate; if a sensitive action is proposed, flags for approval. |
| **Human Approval** | Pauses the run via LangGraph `interrupt()`. On resume with a decision, executes the sensitive tool only if approved. |
| **Responder** | Produces the final answer: from an approved action, from tool results, or from RAG with the final confidence gate (abstain → escalate). |
| **Termination** | Records the terminal outcome and metrics. |

State is a single typed dict; list channels (`tool_results`) use additive reducers.
Checkpointing (`MemorySaver`, swappable for Postgres/Redis) persists partial state under the
conversation id so a paused approval survives across HTTP requests.

## 7. Tools

All five tools go through `tools/base.py::run_with_policy` — input validation, a hard timeout,
bounded retries (tenacity), structured logging, and a `ToolResult` that **never raises**
(failures come back as `ok=False` with a sanitized error).

| Tool | Sensitive? | Purpose |
|---|---|---|
| `search_kb(query)` | no | Ad-hoc KB lookup |
| `get_order_status(order_id)` | no | Order state |
| `check_refund_eligibility(order_id)` | no | Policy check |
| `issue_refund(order_id)` | **yes** | Moves money → human approval required |
| `create_escalation_ticket(summary)` | no* | Hand off to a human |

\* Escalation is the *safe* fallback; gating it behind approval would defeat deflection. Add it
to `sensitive_tools` if your policy requires approval before opening any ticket.

## 8. Human-in-the-loop

Sensitive actions never execute autonomously. Flow: **agent proposes → run pauses on an
`interrupt()` → API returns `status: awaiting_approval` with the proposed action → human calls
`POST /approve` → run resumes with `Command(resume=...)` → tool executes (or the case is
escalated on rejection).** The pause is durable via the checkpointer, so approval can happen
seconds or hours later.

## 9. API surface

| Endpoint | Purpose |
|---|---|
| `POST /chat` | Converse with the agent |
| `POST /approve` | Approve/reject a paused sensitive action |
| `POST /ingest` | Add documents to the KB |
| `GET /health` | Liveness + dependency status |
| `GET /metrics` | Business KPI snapshot (JSON) |
| `GET /metrics/roi` | ROI estimate (JSON) |
| `GET /metrics/prometheus` | Prometheus exposition |
| `GET /conversation/{id}` | Full activity timeline |
| `GET /workflow` | Mermaid graph definition |

OpenAPI is served at `/docs`.

## 10. Security

- **Input validation** at the schema boundary (length bounds, type checks).
- **Rate limiting** per client (slowapi) on `/chat` and `/ingest`.
- **Prompt-injection flagging**: suspicious inputs are annotated; the agent answers only from
  grounded context regardless, so injected instructions have no privileged path.
- **Secrets** via environment variables only; never logged, never returned.
- **Error sanitization**: internal exceptions are logged in full but returned as generic
  messages to callers.

## 11. Observability

Structured JSON logs (structlog) tie every event to a conversation id. The in-memory
conversation store records each user message, plan, retrieval, tool call, confidence
assessment, approval request/decision, and response — this is exactly what the Agent Activity
Panel renders. Prometheus counters/histograms cover conversations (by outcome), tool calls,
interrupts, token counts, cost, and end-to-end + retrieval latency.

---

## KPIs

The agent measures the business objectives directly (`monitoring/metrics.py`,
`GET /metrics`):

| KPI | Definition |
|---|---|
| **Ticket Deflection Rate** | `deflected / total terminal conversations` |
| **Human Escalation Rate** | `(escalated + abstained) / total` |
| **Refund Automation Rate** | `successful refunds / refund attempts` |
| **Avg Response Time** | end-to-end `/chat` latency histogram (`sda_chat_latency_seconds`) |
| **Average API Latency** | same histogram, p50/p95 |
| **Retrieval Latency** | `sda_retrieval_latency_seconds` |
| **Token Cost per Conversation** | `total LLM cost / total conversations` (`avg_cost_per_conversation_usd`) |
| **Tool Failure Rate** | `tool_failures / tool_calls` |

### ROI calculator

`monitoring/roi.py` (`GET /metrics/roi`) turns the measured deflection rate into a business
case, with overridable inputs (monthly ticket volume, minutes per ticket, agent hourly cost):

- **Tickets automated / month** = `volume × deflection_rate`
- **Support hours saved / month** = `tickets_automated × minutes_per_ticket / 60`
- **Labor savings / month** = `hours_saved × agent_hourly_cost`
- **Estimated AI cost / month** = `tickets_automated × measured cost/conversation`
- **Net savings / month** = labor savings − AI cost

Before real traffic accrues, it falls back to sensible demo defaults so the value story is
visible immediately.
