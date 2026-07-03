# Enterprise Support Deflection Agent

> An AI support agent that deflects routine tickets, says **"I don't know"** instead of
> hallucinating, and hands edge cases to a human — built to deploy to production, not a demo.

[![CI](https://github.com/your-org/support-deflection-agent/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)

---

## What it does

| Capability | How |
|---|---|
| Answers from your docs | Retrieval-Augmented Generation over a Qdrant vector index |
| Cites its sources | Every answer carries the chunks (filename, section, URL) it used |
| Refuses to hallucinate | **Confidence gating** combines retrieval score + chunk count + an LLM self-assessment; below threshold it abstains and escalates |
| Takes safe actions | Tools: `get_order_status`, `check_refund_eligibility`, `issue_refund`, `create_escalation_ticket`, `search_kb` |
| Asks a human before sensitive actions | Refunds pause the LangGraph run on an `interrupt()`; a human approves/rejects, then the run resumes (escalation to a human is the safe fallback and is not gated) |
| Is observable | Every prompt, retrieval, tool call, interruption, token count, cost, and latency is recorded and exposed at `/metrics` and on the Agent Activity Panel |

## Architecture at a glance

```
Next.js (Vercel)  ──HTTP──►  FastAPI (Render/Railway)  ──►  LangGraph agent
   chat + activity panel        /chat /ingest /approve         │
                                /metrics /conversation/{id}     ├─► Retriever ─► Qdrant Cloud
                                                                ├─► Confidence gate
                                                                ├─► Tool executor (5 tools)
                                                                └─► Human-in-the-loop interrupt
```

Full design lives in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and the rationale in
[`docs/ADR.md`](docs/ADR.md).

## Repository layout

```
support-deflection-agent/
├── api/            FastAPI app: routes, schemas, dependencies, security
├── agent/          LangGraph state machine: planner, retriever, decision, tools, HITL, responder
├── workflows/      Graph assembly, checkpointing, visualization
├── retrieval/      Ingestion pipeline (parse, clean, chunk), retriever, confidence scoring
├── vectorstore/    Qdrant client wrapper
├── embeddings/     Embedding provider abstraction (OpenAI / local)
├── tools/          The five support tools with validation, timeouts, retries, logging
├── monitoring/     Structured logging, in-memory + Prometheus metrics, cost model
├── web/            Next.js 14 frontend (chat + agent activity panel)
├── deployment/     Dockerfiles, docker-compose, env templates
├── docs/           ADR, architecture, deployment guide, agent-swarm design, roadmap
└── tests/          unit / integration / tool / api / conversation / load / rag-eval
```

## Quick start (local)

```bash
# 1. Backend
cp deployment/.env.example .env          # fill in ANTHROPIC_API_KEY, OPENAI_API_KEY
docker compose -f deployment/docker-compose.yml up -d qdrant
pip install -e ".[dev]"
python -m retrieval.ingest --path ./docs/sample_kb   # build the index
uvicorn api.main:app --reload --port 8000

# 2. Frontend
cd web && npm install && npm run dev      # http://localhost:3000
```

Or run the whole stack:

```bash
docker compose -f deployment/docker-compose.yml up --build
```

## KPIs & ROI

The agent tracks deflection rate, escalation rate, refund-automation rate, response time,
token cost per conversation, and average API latency. The ROI calculator
(`monitoring/roi.py`, surfaced at `GET /metrics/roi`) estimates tickets automated, support
hours saved, and monthly cost savings. See [`docs/ARCHITECTURE.md#kpis`](docs/ARCHITECTURE.md).

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — system design, data flow, KPIs
- [Engineering Decision Record](docs/ADR.md) — why LangGraph / FastAPI / Next.js / Qdrant / embeddings / confidence gating / HITL
- [Deployment guide](docs/DEPLOYMENT.md) — Vercel + Render/Railway + Qdrant Cloud
- [Agent-swarm design](docs/AGENT_SWARM.md) — the 10 specialized build agents
- [Implementation roadmap](docs/ROADMAP.md)

## License

MIT
