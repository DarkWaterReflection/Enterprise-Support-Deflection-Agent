"""Retrieval pipeline: embed query -> top-K search -> threshold -> assemble context.

Returns both the assembled context string (for the LLM) and the structured chunks (for
citations and the activity panel). Records retrieval latency for observability.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from core.config import get_settings
from core.logging import get_logger
from embeddings import get_embedding_provider
from vectorstore import RetrievedChunk, get_vector_store

log = get_logger("retriever")


@dataclass
class RetrievalOutcome:
    chunks: list[RetrievedChunk]
    context: str
    latency_ms: float
    top_score: float
    mean_score: float


def _assemble_context(chunks: list[RetrievedChunk]) -> str:
    """Concatenate chunks with explicit source tags so the model can attribute claims."""
    blocks = []
    for i, c in enumerate(chunks, start=1):
        src = c.metadata.get("title") or c.metadata.get("filename") or "source"
        section = c.metadata.get("section")
        header = f"[{i}] {src}" + (f" — {section}" if section else "")
        blocks.append(f"{header}\n{c.text}")
    return "\n\n---\n\n".join(blocks)


def retrieve(
    query: str,
    top_k: int | None = None,
    metadata_filter: dict[str, Any] | None = None,
) -> RetrievalOutcome:
    settings = get_settings()
    embedder = get_embedding_provider()
    store = get_vector_store()

    started = time.perf_counter()
    query_vec = embedder.embed_query(query)
    chunks = store.search(
        query_vector=query_vec,
        top_k=top_k or settings.retrieval_top_k,
        score_threshold=settings.similarity_threshold,
        metadata_filter=metadata_filter,
    )
    latency_ms = (time.perf_counter() - started) * 1000

    scores = [c.score for c in chunks]
    outcome = RetrievalOutcome(
        chunks=chunks,
        context=_assemble_context(chunks),
        latency_ms=latency_ms,
        top_score=max(scores) if scores else 0.0,
        mean_score=(sum(scores) / len(scores)) if scores else 0.0,
    )
    log.info(
        "retrieval",
        query_chars=len(query),
        n_chunks=len(chunks),
        top_score=round(outcome.top_score, 4),
        latency_ms=round(latency_ms, 2),
    )
    return outcome
