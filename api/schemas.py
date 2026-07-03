"""Request/response models for the API. Validation here is the first security boundary."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from core.config import get_settings


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    conversation_id: str | None = Field(default=None, max_length=64)

    @field_validator("message")
    @classmethod
    def _bounded(cls, v: str) -> str:
        v = v.strip()
        max_chars = get_settings().max_message_chars
        if len(v) > max_chars:
            raise ValueError(f"message exceeds {max_chars} characters")
        if not v:
            raise ValueError("message must not be empty")
        return v


class Citation(BaseModel):
    title: str | None = None
    filename: str | None = None
    section: str | None = None
    source_url: str | None = None
    last_updated: str | None = None
    score: float | None = None


class ChatResponse(BaseModel):
    conversation_id: str
    status: Literal["completed", "awaiting_approval"]
    answer: str | None = None
    outcome: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    confidence: dict[str, Any] | None = None
    proposed_action: dict[str, Any] | None = None
    usage: dict[str, Any] = Field(default_factory=dict)
    retrieval: dict[str, Any] | None = None
    tool_results: list[dict[str, Any]] = Field(default_factory=list)
    latency_ms: float | None = None


class ApproveRequest(BaseModel):
    conversation_id: str
    approved: bool
    note: str | None = Field(default=None, max_length=500)


class IngestDocument(BaseModel):
    text: str = Field(..., min_length=1)
    title: str | None = None
    filename: str | None = None
    source_url: str | None = None


class IngestRequest(BaseModel):
    documents: list[IngestDocument] = Field(..., min_length=1)
    recreate: bool = False


class IngestResponse(BaseModel):
    documents: int
    chunks: int
    collection: str
    skipped: list[str] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: str
    environment: str
    llm_online: bool
    vector_count: int
    answer_model: str
    embedding_model: str
