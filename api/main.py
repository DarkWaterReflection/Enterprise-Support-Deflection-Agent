"""FastAPI application.

Endpoints (all return structured JSON; OpenAPI served at /docs):
    POST /chat                 converse with the agent
    POST /approve              approve/reject a paused sensitive action (HITL resume)
    POST /ingest               add documents to the knowledge base
    GET  /health               liveness + dependency status
    GET  /metrics              business KPI snapshot (JSON)
    GET  /metrics/roi          ROI estimate (JSON)
    GET  /metrics/prometheus   Prometheus exposition for scraping
    GET  /conversation/{id}    full activity timeline for a conversation
    GET  /workflow             Mermaid definition of the agent graph
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from agent.runner import resume, run_turn
from api import schemas
from api.security import detect_prompt_injection, sanitize_error
from core.config import get_settings
from core.logging import configure_logging, get_logger
from monitoring import metrics
from monitoring.roi import ROIInputs, compute_roi
from monitoring.store import store
from retrieval.ingest import ingest_documents
from vectorstore import get_vector_store
from workflows.graph import mermaid_diagram

log = get_logger("api")
settings = get_settings()
limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    get_vector_store()  # warm + ensure collection
    log.info("startup", environment=settings.environment, model=settings.answer_model)
    yield


app = FastAPI(
    title="Enterprise Support Deflection Agent",
    version="0.1.0",
    description="RAG support agent with confidence gating and human-in-the-loop approval.",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.exception_handler(RateLimitExceeded)
async def _rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Slow down."})


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    log.error("unhandled_error", path=request.url.path, error=str(exc))
    return JSONResponse(status_code=500, content={"detail": sanitize_error(exc)})


# ------------------------------------------------------------------------- /chat
@app.post("/chat", response_model=schemas.ChatResponse)
@limiter.limit(settings.rate_limit_chat)
async def chat(request: Request, body: schemas.ChatRequest) -> schemas.ChatResponse:
    started = time.perf_counter()

    if detect_prompt_injection(body.message):
        # Don't obey the injection; the agent still answers only from grounded context,
        # but we annotate the turn so reviewers can see it was flagged.
        log.warning("flagged_injection_attempt", conversation_id=body.conversation_id)

    result = run_turn(body.conversation_id, body.message)
    latency_ms = (time.perf_counter() - started) * 1000
    metrics.CHAT_LATENCY.observe(latency_ms / 1000.0)

    return schemas.ChatResponse(
        conversation_id=result.conversation_id,
        status=result.status,
        answer=result.answer,
        outcome=result.outcome,
        citations=[schemas.Citation(**c) for c in result.citations],
        confidence=result.confidence,
        proposed_action=result.proposed_action,
        usage=result.usage,
        retrieval=result.retrieval,
        tool_results=result.tool_results,
        latency_ms=round(latency_ms, 2),
    )


# ----------------------------------------------------------------------- /approve
@app.post("/approve", response_model=schemas.ChatResponse)
@limiter.limit(settings.rate_limit_chat)
async def approve(request: Request, body: schemas.ApproveRequest) -> schemas.ChatResponse:
    started = time.perf_counter()
    try:
        result = resume(body.conversation_id, approved=body.approved, note=body.note)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    latency_ms = (time.perf_counter() - started) * 1000
    metrics.CHAT_LATENCY.observe(latency_ms / 1000.0)

    return schemas.ChatResponse(
        conversation_id=result.conversation_id,
        status=result.status,
        answer=result.answer,
        outcome=result.outcome,
        citations=[schemas.Citation(**c) for c in result.citations],
        confidence=result.confidence,
        proposed_action=result.proposed_action,
        usage=result.usage,
        retrieval=result.retrieval,
        tool_results=result.tool_results,
        latency_ms=round(latency_ms, 2),
    )


# ------------------------------------------------------------------------ /ingest
@app.post("/ingest", response_model=schemas.IngestResponse)
@limiter.limit(settings.rate_limit_ingest)
async def ingest(request: Request, body: schemas.IngestRequest) -> schemas.IngestResponse:
    docs = []
    for d in body.documents:
        meta = {"title": d.title, "filename": d.filename, "source_url": d.source_url}
        meta = {k: v for k, v in meta.items() if v is not None}
        docs.append((d.text, meta))
    result = ingest_documents(docs, recreate=body.recreate)
    return schemas.IngestResponse(
        documents=result.documents,
        chunks=result.chunks,
        collection=result.collection,
        skipped=result.skipped,
    )


# ------------------------------------------------------------------------ /health
@app.get("/health", response_model=schemas.HealthResponse)
async def health() -> schemas.HealthResponse:
    from agent.llm import get_llm

    return schemas.HealthResponse(
        status="ok",
        environment=settings.environment,
        llm_online=get_llm().available,
        vector_count=get_vector_store().count(),
        answer_model=settings.answer_model,
        embedding_model=settings.embedding_model,
    )


# ----------------------------------------------------------------------- /metrics
@app.get("/metrics")
async def metrics_kpis() -> dict:
    return metrics.compute_kpis().__dict__


@app.get("/metrics/roi")
async def metrics_roi(
    monthly_ticket_volume: int = 5000,
    minutes_per_ticket: float = 8.0,
    agent_hourly_cost_usd: float = 25.0,
) -> dict:
    result = compute_roi(
        ROIInputs(
            monthly_ticket_volume=monthly_ticket_volume,
            minutes_per_ticket=minutes_per_ticket,
            agent_hourly_cost_usd=agent_hourly_cost_usd,
        )
    )
    return result.__dict__


@app.get("/metrics/prometheus")
async def metrics_prometheus() -> PlainTextResponse:
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ------------------------------------------------------------- /conversation/{id}
@app.get("/conversation/{conversation_id}")
async def get_conversation(conversation_id: str) -> dict:
    conv = store.get(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv.to_dict()


# ----------------------------------------------------------------------- /workflow
@app.get("/workflow", response_class=PlainTextResponse)
async def workflow() -> str:
    return mermaid_diagram()
