"""Local open-source embeddings via fastembed (ONNX runtime, no GPU, no API key).

Default model: BAAI/bge-small-en-v1.5 (384 dimensions). Set
EMBEDDING_PROVIDER=fastembed, EMBEDDING_MODEL=BAAI/bge-small-en-v1.5, EMBEDDING_DIM=384.
BGE recommends a short instruction prefix on queries (not on documents) for retrieval.
"""
from __future__ import annotations

from embeddings.base import EmbeddingProvider

_BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class FastEmbedProvider(EmbeddingProvider):
    def __init__(self, model: str = "BAAI/bge-small-en-v1.5") -> None:
        from fastembed import TextEmbedding

        self.model_name = model
        self._model = TextEmbedding(model_name=model)
        self.dim = len(next(iter(self._model.embed(["dimension probe"]))))
        self._query_prefix = _BGE_QUERY_PREFIX if "bge" in model.lower() else ""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.embed([self._query_prefix + text]))).tolist()
