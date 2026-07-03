"""RAG retrieval-quality evaluation: Precision@K / Recall@K over a labeled query set.

Each query is labeled with the source file that should be retrieved. We compute standard
IR metrics so retrieval regressions are caught in CI. (Absolute numbers are modest under the
offline hash-embedding provider; with a real embedding model they are substantially higher —
this test guards the *pipeline*, and the thresholds below are the offline floor.)
"""
from __future__ import annotations

from retrieval.retriever import retrieve

# query -> filename that should appear in the retrieved set
LABELED = [
    ("return refund within 30 days money back", "returns.md"),
    ("standard shipping business days expedited cost", "shipping.md"),
    ("forgot password reset link email login", "account.md"),
]
K = 3


def _precision_recall_at_k(query: str, expected: str, k: int) -> tuple[float, float]:
    chunks = retrieve(query, top_k=k).chunks[:k]
    hits = [c for c in chunks if c.metadata.get("filename") == expected]
    precision = len(hits) / max(1, len(chunks))
    recall = 1.0 if hits else 0.0  # one relevant doc per query
    return precision, recall


def test_recall_at_k_floor():
    recalls = [_precision_recall_at_k(q, e, K)[1] for q, e in LABELED]
    mean_recall = sum(recalls) / len(recalls)
    assert mean_recall >= 0.66, f"recall@{K}={mean_recall:.2f} below offline floor"


def test_precision_at_k_floor():
    precisions = [_precision_recall_at_k(q, e, K)[0] for q, e in LABELED]
    mean_precision = sum(precisions) / len(precisions)
    assert mean_precision > 0.0
