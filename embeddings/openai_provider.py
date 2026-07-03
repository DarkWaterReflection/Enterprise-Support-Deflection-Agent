"""OpenAI embedding provider (text-embedding-3-small by default).

Chosen as the default for the hosted product: 1536-dim, strong MTEB retrieval quality,
~$0.02 / 1M tokens, and no GPU to operate. Batched and retried for ingestion throughput.
"""
from __future__ import annotations

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from embeddings.base import EmbeddingProvider

_BATCH = 128


class OpenAIEmbeddingProvider(EmbeddingProvider):
    def __init__(self, api_key: str, model: str, dim: int) -> None:
        self._client = OpenAI(api_key=api_key)
        self.model_name = model
        self.dim = dim

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, max=10))
    def _embed(self, texts: list[str]) -> list[list[float]]:
        resp = self._client.embeddings.create(model=self.model_name, input=texts)
        # API preserves input order; sort defensively by index regardless.
        return [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), _BATCH):
            out.extend(self._embed(texts[i : i + _BATCH]))
        return out

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text])[0]
