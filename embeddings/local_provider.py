"""Deterministic local embedding provider.

A dependency-free, hash-based embedding used for tests, CI, and air-gapped demos where
no embedding API key is available. It is NOT semantically meaningful — it only guarantees
that identical text maps to identical vectors and that the pipeline (chunk -> embed ->
index -> retrieve) runs end-to-end offline. Swap in a real BGE/nomic model for production
local deployments (see docs/ADR.md).
"""
from __future__ import annotations

import hashlib
import math

from embeddings.base import EmbeddingProvider


class LocalEmbeddingProvider(EmbeddingProvider):
    def __init__(self, dim: int = 1536, model: str = "local-hash-v1") -> None:
        self.dim = dim
        self.model_name = model

    def _vector(self, text: str) -> list[float]:
        # Bag-of-words: each distinct token maps to exactly one bucket, so documents that
        # share no tokens are (near-)orthogonal and score ~0. This makes the offline
        # confidence gate behave like real lexical retrieval for tests/demos.
        vec = [0.0] * self.dim
        tokens = [t for t in text.lower().split() if t] or [text]
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "big") % self.dim
            vec[idx] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)
