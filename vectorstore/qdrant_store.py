"""Qdrant vector store wrapper.

Why Qdrant: open-source, self-hostable AND available as a managed cloud, first-class
metadata filtering, fast HNSW search, and a clean Python client. See docs/ADR.md for the
trade-offs vs ChromaDB / Pinecone / pgvector.

When ``QDRANT_URL`` points at ``:memory:`` (or is empty) we use an in-process client so
tests and offline demos need no running Qdrant.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from core.config import get_settings
from core.logging import get_logger

log = get_logger("vectorstore")


@dataclass
class RetrievedChunk:
    """A chunk returned from search, carrying its similarity score and provenance."""

    id: str
    text: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def citation(self) -> dict[str, Any]:
        m = self.metadata
        return {
            "title": m.get("title"),
            "filename": m.get("filename"),
            "section": m.get("section"),
            "source_url": m.get("source_url"),
            "last_updated": m.get("last_updated"),
            "score": round(self.score, 4),
        }


class QdrantStore:
    def __init__(self, client: QdrantClient, collection: str, dim: int) -> None:
        self._client = client
        self._collection = collection
        self._dim = dim

    # ----------------------------------------------------------- collection mgmt
    def ensure_collection(self, recreate: bool = False) -> None:
        exists = self._client.collection_exists(self._collection)
        if exists and recreate:
            self._client.delete_collection(self._collection)
            exists = False
        if not exists:
            self._client.create_collection(
                collection_name=self._collection,
                vectors_config=qm.VectorParams(size=self._dim, distance=qm.Distance.COSINE),
            )
            log.info("collection_created", collection=self._collection, dim=self._dim)

    def count(self) -> int:
        if not self._client.collection_exists(self._collection):
            return 0
        return self._client.count(self._collection, exact=True).count

    # --------------------------------------------------------------- write path
    def upsert(self, vectors: list[list[float]], payloads: list[dict[str, Any]]) -> list[str]:
        self.ensure_collection()
        ids = [str(uuid.uuid4()) for _ in vectors]
        points = [
            qm.PointStruct(id=pid, vector=vec, payload=payload)
            for pid, vec, payload in zip(ids, vectors, payloads, strict=True)
        ]
        self._client.upsert(collection_name=self._collection, points=points)
        log.info("upsert", collection=self._collection, n=len(points))
        return ids

    # ---------------------------------------------------------------- read path
    def search(
        self,
        query_vector: list[float],
        top_k: int,
        score_threshold: float | None = None,
        metadata_filter: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        if not self._client.collection_exists(self._collection):
            return []

        qfilter = None
        if metadata_filter:
            qfilter = qm.Filter(
                must=[
                    qm.FieldCondition(key=k, match=qm.MatchValue(value=v))
                    for k, v in metadata_filter.items()
                ]
            )

        response = self._client.query_points(
            collection_name=self._collection,
            query=query_vector,
            limit=top_k,
            score_threshold=score_threshold,
            query_filter=qfilter,
            with_payload=True,
        )
        hits = response.points
        return [
            RetrievedChunk(
                id=str(h.id),
                text=(h.payload or {}).get("text", ""),
                score=float(h.score),
                metadata={k: v for k, v in (h.payload or {}).items() if k != "text"},
            )
            for h in hits
        ]


@lru_cache
def get_vector_store() -> QdrantStore:
    settings = get_settings()
    url = settings.qdrant_url
    if not url or url == ":memory:":
        client = QdrantClient(location=":memory:")
    else:
        client = QdrantClient(url=url, api_key=settings.qdrant_api_key)
    store = QdrantStore(client, settings.qdrant_collection, settings.embedding_dim)
    store.ensure_collection()
    return store
