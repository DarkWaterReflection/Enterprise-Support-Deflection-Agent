# RUFLO Agent Swarm — Build Design

This document describes how the project is decomposed into **10 specialized development agents**
that can build and maintain the system in parallel. Each agent has a single clear
responsibility, typed inputs and outputs, explicit dependencies, and measurable success criteria.
This is the *build-time* org chart — distinct from the *runtime* LangGraph agent nodes.

```
                        ┌─────────────────────┐
                        │  A0  Orchestrator   │  plans, sequences, integrates, gates merges
                        └──────────┬──────────┘
        ┌──────────────┬──────────┼───────────┬───────────────┬──────────────┐
        ▼              ▼          ▼           ▼               ▼              ▼
   A1 Ingestion   A2 Vector   A3 Retrieval  A4 Agent/Graph  A5 Tools/HITL  A6 API
        │              │          │           │               │              │
        └──────────────┴──────────┴─────┬─────┴───────────────┴──────────────┘
                                         ▼
                       A7 Frontend   A8 Observability   A9 DevOps/CI   (cross-cutting)
```

Dependencies flow left→right and bottom feeds the runtime; the Orchestrator owns integration.

---

## A0 — Orchestrator / Tech Lead
- **Responsibility.** Decompose the spec, sequence the work, own module contracts (the shared
  `AgentState`, `ToolResult`, and API schemas), resolve cross-agent conflicts, and gate merges.
- **Inputs.** Product spec, KPIs, architecture constraints.
- **Outputs.** Task graph, interface contracts, ADRs, definition-of-done per module.
- **Depends on.** Nothing (root).
- **Success.** All modules integrate on a clean clone; CI green; every KPI in the spec is
  measurable end-to-end.

## A1 — Ingestion Engineer
- **Responsibility.** Parse (`.md/.pdf/.html/.txt`) → clean → extract metadata → token-aware,
  section-aware chunking (~500 tok / ~50 overlap).
- **Inputs.** Raw documents; chunk-size config.
- **Outputs.** `retrieval/parsers.py`, `retrieval/chunking.py`, `retrieval/ingest.py`, ingest CLI.
- **Depends on.** A0 (metadata schema), A2 (upsert interface), A5 (embedding interface via A3).
- **Success.** Round-trips every supported format; chunks carry full provenance; ingest is
  idempotent; unit tests on boundary/overlap correctness.

## A2 — Vector Store Engineer
- **Responsibility.** Qdrant wrapper: collection lifecycle, upsert, filtered similarity search
  with a score floor; in-process `:memory:` mode.
- **Inputs.** Embedding dim, collection name, similarity threshold.
- **Outputs.** `vectorstore/qdrant_store.py`, `RetrievedChunk`.
- **Depends on.** A0.
- **Success.** Same code path local↔cloud; metadata filtering verified; search returns scored,
  attributed chunks.

## A3 — Retrieval & Confidence Engineer
- **Responsibility.** Top-K retrieval + context assembly + citations; the **multi-signal
  confidence gate**; RAG-quality evaluation (Precision@K / Recall@K).
- **Inputs.** Query, retrieved chunks, LLM self-score.
- **Outputs.** `retrieval/retriever.py`, `retrieval/confidence.py`, `tests/test_rag_eval.py`.
- **Depends on.** A2, A1.
- **Success.** Non-answerable queries abstain; RAG-eval floors hold in CI; latency measured.

## A4 — Agent / Graph Engineer
- **Responsibility.** LangGraph state machine: planner, decision, responder, termination;
  checkpointing; workflow visualization; the LLM client (structured outputs, offline fallback).
- **Inputs.** State contract, prompts, tool specs, confidence gate.
- **Outputs.** `agent/{state,nodes,llm,prompts,runner}.py`, `workflows/graph.py`.
- **Depends on.** A3, A5.
- **Success.** Deterministic routing; abstain→escalate wired; runs offline and online; graph
  renders.

## A5 — Tools & HITL Engineer
- **Responsibility.** The five tools with validation/timeout/retry/logging; the mock commerce
  backend; the **human-approval interrupt** and resume.
- **Inputs.** Tool contracts, sensitive-tool policy.
- **Outputs.** `tools/{base,backend,registry}.py`, `human_approval` node.
- **Depends on.** A0, A4 (graph integration).
- **Success.** Tools never crash a request (structured `ok=False`); refund pauses and resumes
  correctly; sensitive-action policy enforced.

## A6 — API Engineer
- **Responsibility.** FastAPI surface, request/response schemas, security boundary (validation,
  rate limiting, injection flagging, error sanitization), OpenAPI.
- **Inputs.** Runner interface, schemas, security config.
- **Outputs.** `api/{main,schemas,security}.py`.
- **Depends on.** A4, A5, A8.
- **Success.** All endpoints return structured JSON; 404/409/429 handled; OpenAPI generated;
  API + conversation tests pass.

## A7 — Frontend Engineer
- **Responsibility.** Next.js chat UI + **Agent Activity Panel** (retrieved docs & scores, tool
  calls, workflow graph, tokens/cost/latency, confidence, approval requests); BFF proxy routes.
- **Inputs.** API schemas, `/workflow` diagram, KPI shapes.
- **Outputs.** `web/` app.
- **Depends on.** A6.
- **Success.** A full deflect / abstain / approval flow is visible and inspectable; approvals
  round-trip through the UI.

## A8 — Observability Engineer
- **Responsibility.** Structured logging, conversation/event store, Prometheus metrics, the cost
  model, KPI aggregation, ROI calculator.
- **Inputs.** Events from every node; pricing table.
- **Outputs.** `monitoring/{logging?,store,metrics,pricing,roi}.py`, `core/logging.py`.
- **Depends on.** A0; consumed by A4/A5/A6/A7.
- **Success.** Every KPI in the spec is computed from real events; `/metrics` and `/metrics/roi`
  return correct numbers; panel data is complete.

## A9 — DevOps / CI Engineer
- **Responsibility.** Dockerfiles, docker-compose, `.env.example`, GitHub Actions (lint, type,
  test, build), deployment wiring (Vercel/Render/Railway/Qdrant Cloud).
- **Inputs.** App entrypoints, dependency manifests.
- **Outputs.** `deployment/`, `.github/workflows/ci.yml`, `.dockerignore`, `DEPLOYMENT.md`.
- **Success.** Offline CI green; images build; a clean clone deploys by the guide.

---

## Coordination model

- **Contracts first.** A0 freezes the `AgentState`, `ToolResult`, and API schemas before parallel
  work starts; changes to a contract require an A0-owned ADR.
- **Offline-first is a hard rule.** Every agent's module must run with no API keys so integration
  and CI stay hermetic (A8/A9 enforce).
- **Definition of done, per module.** typed public interface + docstring rationale + tests +
  wired into observability + passes ruff/mypy/pytest.
- **Integration cadence.** A0 merges bottom-up (A1→A2→A3→A4/A5→A6→A7), running the full suite at
  each layer so a regression is caught at the boundary that introduced it.
