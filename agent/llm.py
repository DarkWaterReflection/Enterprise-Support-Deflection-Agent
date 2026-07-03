"""Claude LLM client wrapper.

Thin layer over the official Anthropic SDK that the agent uses for two jobs:

  * ``plan_tools`` — let the model choose which tools to call (tool-use), and
  * ``generate_answer`` — produce a grounded answer plus a 0-1 self-confidence score,
    using structured outputs so the response is always valid JSON.

When no ``ANTHROPIC_API_KEY`` is configured the client runs in **offline mode**: planning
returns no tool calls and answering falls back to an extractive response over the retrieved
context. This keeps the entire pipeline runnable in CI and air-gapped demos with zero keys,
while production simply sets the key. Effort/adaptive-thinking are attached only for models
that support them (e.g. Opus 4.x / Sonnet 4.6) to avoid 400s on Haiku.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from core.config import get_settings
from core.logging import get_logger

log = get_logger("llm")

# Models that accept output_config.effort + adaptive thinking.
_EFFORT_MODELS = {"claude-opus-4-8", "claude-opus-4-7", "claude-opus-4-6", "claude-sonnet-4-6", "claude-fable-5"}

_ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "description": "The grounded answer to the user."},
        "confidence": {
            "type": "number",
            "description": "0-1 self-rated confidence the answer is fully supported by the provided sources.",
        },
        "used_source_indices": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "1-based indices of the sources actually used.",
        },
    },
    "required": ["answer", "confidence", "used_source_indices"],
    "additionalProperties": False,
}


@dataclass
class ToolCall:
    name: str
    input: dict[str, Any]


@dataclass
class PlanResult:
    tool_calls: list[ToolCall]
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = "offline"


@dataclass
class AnswerResult:
    answer: str
    confidence: float
    used_source_indices: list[int] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = "offline"


class LLMClient:
    def __init__(self) -> None:
        s = get_settings()
        self.model = s.answer_model
        self.max_tokens = s.answer_max_tokens
        self.effort = s.answer_effort
        self._client = None
        if s.anthropic_api_key:
            import anthropic

            self._client = anthropic.Anthropic(api_key=s.anthropic_api_key)

    @property
    def available(self) -> bool:
        return self._client is not None

    def _extra_params(self) -> dict[str, Any]:
        if self.model in _EFFORT_MODELS:
            return {
                "thinking": {"type": "adaptive"},
                "output_config": {"effort": self.effort},
            }
        return {}

    # ------------------------------------------------------------------ planning
    def plan_tools(self, system: str, user_message: str, tools: list[dict]) -> PlanResult:
        if not self.available:
            return PlanResult(tool_calls=[])
        try:
            resp = self._client.messages.create(  # type: ignore[union-attr]
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                tools=tools,
                messages=[{"role": "user", "content": user_message}],
            )
            calls = [
                ToolCall(name=b.name, input=dict(b.input or {}))
                for b in resp.content
                if getattr(b, "type", None) == "tool_use"
            ]
            return PlanResult(
                tool_calls=calls,
                input_tokens=resp.usage.input_tokens,
                output_tokens=resp.usage.output_tokens,
                model=self.model,
            )
        except Exception as exc:  # noqa: BLE001 - planning failures degrade, never crash
            log.warning("plan_failed", error=str(exc))
            return PlanResult(tool_calls=[])

    # ------------------------------------------------------------------ answering
    def generate_answer(self, system: str, context: str, question: str) -> AnswerResult:
        if not self.available:
            return self._offline_answer(context, question)

        user = (
            f"Knowledge base sources:\n\n{context}\n\n"
            f"Customer question: {question}\n\n"
            "Answer ONLY using the sources above. If the sources do not contain the answer, "
            "set confidence below 0.3 and say you are not certain."
        )
        try:
            resp = self._client.messages.create(  # type: ignore[union-attr]
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={
                    "format": {"type": "json_schema", "schema": _ANSWER_SCHEMA}
                },
            )
            text = next((b.text for b in resp.content if getattr(b, "type", None) == "text"), "{}")
            parsed = json.loads(text)
            return AnswerResult(
                answer=parsed.get("answer", ""),
                confidence=float(parsed.get("confidence", 0.0)),
                used_source_indices=list(parsed.get("used_source_indices", [])),
                input_tokens=resp.usage.input_tokens,
                output_tokens=resp.usage.output_tokens,
                model=self.model,
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("answer_failed", error=str(exc))
            return self._offline_answer(context, question)

    @staticmethod
    def _offline_answer(context: str, question: str) -> AnswerResult:
        """Deterministic extractive fallback used when no LLM is configured.

        Confidence reflects whether the retrieved context is non-empty; this lets the
        confidence gate and HITL flow be exercised end-to-end without an API key.
        """
        if not context.strip():
            return AnswerResult(answer="", confidence=0.0, used_source_indices=[])
        snippet = context.split("\n\n---\n\n")[0]
        answer = (
            "Based on the knowledge base:\n\n"
            f"{snippet[:600].strip()}\n\n"
            "(Offline mode: extractive answer. Configure ANTHROPIC_API_KEY for a synthesized response.)"
        )
        return AnswerResult(answer=answer, confidence=0.7, used_source_indices=[1])


_client: LLMClient | None = None


def get_llm() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient()
    return _client
