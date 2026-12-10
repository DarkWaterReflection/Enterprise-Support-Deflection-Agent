"""Test configuration — forces fully-offline mode before any app import.

In-memory Qdrant, deterministic local embeddings, and no API keys, so the entire pipeline
(ingest -> retrieve -> gate -> tools -> HITL) runs hermetically in CI.
"""
from __future__ import annotations

import os

os.environ.setdefault("QDRANT_URL", ":memory:")
os.environ.setdefault("EMBEDDING_PROVIDER", "local")
os.environ.setdefault("ANTHROPIC_API_KEY", "")
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ["GEMINI_API_KEY"] = ""  # tests never call a live model
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("CONFIDENCE_THRESHOLD", "0.30")  # local embeddings score lower
os.environ.setdefault("SIMILARITY_THRESHOLD", "0.05")

import pytest  # noqa: E402

SAMPLE_DOCS = [
    (
        "# Returns and Refunds\n\nYou may return most items within 30 days of delivery for a "
        "full refund. Refunds are issued to the original payment method within 5-7 business days.",
        {"title": "Returns and Refunds", "filename": "returns.md"},
    ),
    (
        "# Shipping\n\nStandard shipping takes 3-5 business days and is free on orders over $50. "
        "Expedited shipping costs $12 and takes 2 business days.",
        {"title": "Shipping", "filename": "shipping.md"},
    ),
    (
        "# Password Reset\n\nClick Forgot password on the login page and enter your email to "
        "receive a reset link valid for one hour.",
        {"title": "Account", "filename": "account.md"},
    ),
]


@pytest.fixture(scope="session", autouse=True)
def _seed_kb():
    from retrieval.ingest import ingest_documents

    ingest_documents(SAMPLE_DOCS, recreate=True)
    yield


@pytest.fixture(autouse=True)
def _reset_backends():
    """Restore the process-wide mock backends before every test.

    Tools mutate shared state (a refund flips ``Order.refunded``, escalations append
    tickets). Reseeding keeps tests order-independent and hermetic.
    """
    from tools import backend

    backend.commerce._seed()
    backend.commerce._refunds.clear()
    backend.tickets.tickets.clear()
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from api.main import app

    return TestClient(app)
