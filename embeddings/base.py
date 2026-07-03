"""Embedding provider interface.

We abstract the embedding backend so the choice of model (OpenAI text-embedding-3-small
by default, a local BGE/nomic model in air-gapped deployments) is a configuration decision,
not a code change. See docs/ADR.md for the selection rationale.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    """Turns text into dense vectors. Implementations must be deterministic per model."""

    #: Vector dimensionality, used to size the Qdrant collection.
    dim: int

    #: Human-readable model identifier, stored in chunk metadata for provenance.
    model_name: str

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of documents (ingestion path)."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """Embed a single query (retrieval path)."""
