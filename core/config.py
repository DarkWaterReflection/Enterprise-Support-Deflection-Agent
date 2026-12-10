"""Central application configuration.

All tunable behavior lives here so the agent's safety posture (confidence thresholds,
model choice, retrieval depth) is auditable in one place and overridable per environment.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ------------------------------------------------------------------ secrets
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    # Google Gemini: used for generation when GEMINI_API_KEY is set and ANTHROPIC_API_KEY is empty.
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")
    qdrant_url: str = Field(default="http://localhost:6333", alias="QDRANT_URL")
    qdrant_api_key: str | None = Field(default=None, alias="QDRANT_API_KEY")

    # ------------------------------------------------------------------- models
    # Generation model. Defaults to a cost-effective tier suitable for support
    # deflection; override with ANSWER_MODEL=claude-opus-4-8 for max quality.
    answer_model: str = Field(default="claude-haiku-4-5", alias="ANSWER_MODEL")
    # Effort controls thinking depth / token spend on supported models.
    answer_effort: Literal["low", "medium", "high"] = Field(default="low", alias="ANSWER_EFFORT")
    answer_max_tokens: int = Field(default=1024, alias="ANSWER_MAX_TOKENS")

    # "fastembed" runs an open-source model (e.g. BAAI/bge-small-en-v1.5, 384-dim) locally via ONNX.
    embedding_provider: Literal["openai", "local", "fastembed"] = Field(
        default="openai", alias="EMBEDDING_PROVIDER"
    )
    embedding_model: str = Field(default="text-embedding-3-small", alias="EMBEDDING_MODEL")
    embedding_dim: int = Field(default=1536, alias="EMBEDDING_DIM")

    # ---------------------------------------------------------------- retrieval
    qdrant_collection: str = Field(default="support_kb", alias="QDRANT_COLLECTION")
    chunk_tokens: int = Field(default=500, alias="CHUNK_TOKENS")
    chunk_overlap_tokens: int = Field(default=50, alias="CHUNK_OVERLAP_TOKENS")
    retrieval_top_k: int = Field(default=5, alias="RETRIEVAL_TOP_K")
    # Cosine similarity floor; chunks below this are discarded before assembly.
    similarity_threshold: float = Field(default=0.30, alias="SIMILARITY_THRESHOLD")

    # ------------------------------------------------------------ confidence gate
    # Combined-confidence floor. Below this the agent abstains and escalates.
    confidence_threshold: float = Field(default=0.55, alias="CONFIDENCE_THRESHOLD")
    # Minimum number of above-threshold chunks required to even attempt an answer.
    min_relevant_chunks: int = Field(default=1, alias="MIN_RELEVANT_CHUNKS")
    # Model-doubt veto: if the model's own support rating is below this, abstain no matter how
    # similar the retrieved text looks. Matches the answer prompt's contract ("if the sources do
    # not contain the answer, set confidence below 0.3"), so retrieval can't outvote "I don't know".
    min_llm_self_confidence: float = Field(default=0.3, alias="MIN_LLM_SELF_CONFIDENCE")

    abstain_message: str = Field(
        default=(
            "I don't have enough confidence to answer this accurately. "
            "I'm routing this conversation to a human support specialist."
        ),
        alias="ABSTAIN_MESSAGE",
    )

    # --------------------------------------------------------- human-in-the-loop
    # Tools that may never run without explicit human approval. Money movement is gated
    # by default; auto-escalation to a human (create_escalation_ticket on abstain) is the
    # SAFE path and is intentionally NOT gated. Add "create_escalation_ticket" here if your
    # policy requires approval before any ticket is opened. See docs/ADR.md.
    sensitive_tools: tuple[str, ...] = ("issue_refund",)
    # Auto-approve refunds strictly below this amount (0 = always require approval).
    refund_auto_approve_under: float = Field(default=0.0, alias="REFUND_AUTO_APPROVE_UNDER")

    # ----------------------------------------------------------------- security
    rate_limit_chat: str = Field(default="30/minute", alias="RATE_LIMIT_CHAT")
    rate_limit_ingest: str = Field(default="5/minute", alias="RATE_LIMIT_INGEST")
    cors_origins: str = Field(default="http://localhost:3000", alias="CORS_ORIGINS")
    max_message_chars: int = Field(default=4000, alias="MAX_MESSAGE_CHARS")

    # ------------------------------------------------------------------ runtime
    environment: Literal["development", "staging", "production"] = Field(
        default="development", alias="ENVIRONMENT"
    )
    tool_timeout_seconds: float = Field(default=10.0, alias="TOOL_TIMEOUT_SECONDS")
    tool_max_retries: int = Field(default=2, alias="TOOL_MAX_RETRIES")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
