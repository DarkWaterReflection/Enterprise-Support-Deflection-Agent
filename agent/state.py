"""LangGraph agent state.

A single typed dict threaded through every node. Lists use additive reducers so partial
node outputs merge cleanly; scalars are last-write-wins.
"""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class AgentState(TypedDict, total=False):
    conversation_id: str
    user_message: str

    # planning
    plan: dict[str, Any]                       # {"intent": str, "proposed_tools": [...]}
    proposed_action: dict[str, Any] | None     # the sensitive action awaiting approval

    # retrieval + confidence
    retrieval: dict[str, Any]                  # {"chunks":[...], "top_score":..., ...}
    confidence: dict[str, Any]

    # tools
    tool_results: Annotated[list[dict[str, Any]], operator.add]

    # human-in-the-loop
    approval_required: bool
    approved: bool | None
    approval_note: str | None

    # output
    answer: str
    citations: list[dict[str, Any]]
    outcome: str                               # deflected | escalated | abstained | awaiting_approval

    # accounting
    usage: dict[str, Any]                      # {"input_tokens","output_tokens","cost_usd"}

    error: str | None
