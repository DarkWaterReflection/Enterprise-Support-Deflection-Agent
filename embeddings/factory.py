from __future__ import annotations

from functools import lru_cache

from core.config import get_settings
from embeddings.base import EmbeddingProvider
from embeddings.local_provider import LocalEmbeddingProvider


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    settings = get_settings()
    if settings.embedding_provider == "openai" and settings.openai_api_key:
        # Imported lazily so the package works without the OpenAI key in offline tests.
        from embeddings.openai_provider import OpenAIEmbeddingProvider

        return OpenAIEmbeddingProvider(
            api_key=settings.openai_api_key,
            model=settings.embedding_model,
            dim=settings.embedding_dim,
        )
    if settings.embedding_provider == "fastembed":
        from embeddings.fastembed_provider import FastEmbedProvider

        return FastEmbedProvider(model=settings.embedding_model)
    # Fallback: deterministic offline provider (tests, CI, air-gapped demos).
    return LocalEmbeddingProvider(dim=settings.embedding_dim)
