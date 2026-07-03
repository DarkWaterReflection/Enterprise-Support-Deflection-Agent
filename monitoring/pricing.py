"""Token pricing & cost computation.

Prices are USD per 1M tokens, current as of the Claude model catalog (2026-06).
Keep this table in sync with platform.claude.com/pricing. Unknown models fall back to a
conservative default so cost is never silently reported as zero.
"""
from __future__ import annotations

# (input_per_mtok, output_per_mtok)
MODEL_PRICING: dict[str, tuple[float, float]] = {
    "claude-fable-5": (10.00, 50.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-opus-4-7": (5.00, 25.00),
    "claude-opus-4-6": (5.00, 25.00),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-haiku-4-5": (1.00, 5.00),
}

# Embedding pricing (USD per 1M tokens).
EMBEDDING_PRICING: dict[str, float] = {
    "text-embedding-3-small": 0.02,
    "text-embedding-3-large": 0.13,
    "local-hash-v1": 0.0,
}

_DEFAULT_LLM = (5.00, 25.00)


def llm_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    in_rate, out_rate = MODEL_PRICING.get(model, _DEFAULT_LLM)
    return (input_tokens * in_rate + output_tokens * out_rate) / 1_000_000


def embedding_cost(model: str, tokens: int) -> float:
    rate = EMBEDDING_PRICING.get(model, 0.02)
    return tokens * rate / 1_000_000
