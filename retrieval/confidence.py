"""Confidence gating — the feature that lets the agent say "I don't know".

The combined confidence score blends three independent signals:

  1. Retrieval similarity (top + mean cosine score)  -> is there supporting material?
  2. Coverage (count of above-threshold chunks)       -> is the support broad or a fluke?
  3. LLM self-assessment (0-1, produced at answer time) -> can the model actually answer
     from the retrieved context without inventing facts?

We deliberately fuse heterogeneous signals: a high similarity score alone is not enough
(the docs may be on-topic but not contain the answer), and the LLM's self-rating alone is
not trustworthy (models are overconfident). Requiring agreement reduces hallucination.

If the combined score is below ``confidence_threshold`` OR there are fewer than
``min_relevant_chunks`` relevant chunks, the agent abstains and escalates.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.config import get_settings


@dataclass
class ConfidenceAssessment:
    score: float
    should_answer: bool
    retrieval_component: float
    coverage_component: float
    llm_component: float
    reason: str


def _coverage_component(n_relevant: int, top_k: int) -> float:
    if n_relevant <= 0:
        return 0.0
    # Saturating: 1 chunk -> partial, 3+ chunks -> full coverage credit.
    return min(1.0, n_relevant / 3.0)


def assess_confidence(
    *,
    top_score: float,
    mean_score: float,
    n_relevant_chunks: int,
    llm_self_score: float | None = None,
) -> ConfidenceAssessment:
    """Fuse retrieval, coverage and (optional) LLM signals into a gating decision."""
    settings = get_settings()

    # Retrieval component: emphasize the best hit but reward consistent support.
    retrieval = 0.7 * top_score + 0.3 * mean_score
    coverage = _coverage_component(n_relevant_chunks, settings.retrieval_top_k)

    if llm_self_score is None:
        # Pre-answer gate (no LLM signal yet): weight retrieval + coverage only.
        score = 0.7 * retrieval + 0.3 * coverage
        llm_component = 0.0
    else:
        llm_component = max(0.0, min(1.0, llm_self_score))
        score = 0.45 * retrieval + 0.2 * coverage + 0.35 * llm_component

    has_chunks = n_relevant_chunks >= settings.min_relevant_chunks
    model_doubts = llm_self_score is not None and llm_component < settings.min_llm_self_confidence
    should_answer = has_chunks and score >= settings.confidence_threshold and not model_doubts

    if not has_chunks:
        reason = "no_relevant_chunks"
    elif model_doubts:
        # The model says the sources don't support an answer: similar-looking text can't override that.
        reason = "model_not_confident"
    elif not should_answer:
        reason = "below_threshold"
    else:
        reason = "confident"

    return ConfidenceAssessment(
        score=round(score, 4),
        should_answer=should_answer,
        retrieval_component=round(retrieval, 4),
        coverage_component=round(coverage, 4),
        llm_component=round(llm_component, 4),
        reason=reason,
    )
