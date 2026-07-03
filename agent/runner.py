"""Agent runner — the boundary the API calls.

Wraps the compiled LangGraph with thread-scoped checkpointing and translates the graph's
interrupt state into a clean result the API can serialize. One conversation == one thread id.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from langgraph.types import Command

from core.logging import get_logger
from monitoring.store import store
from workflows.graph import get_compiled_graph

log = get_logger("runner")

_APPROVAL_NODE = "human_approval"


@dataclass
class TurnResult:
    conversation_id: str
    status: str  # "completed" | "awaiting_approval"
    answer: str | None = None
    outcome: str | None = None
    citations: list[dict[str, Any]] = field(default_factory=list)
    confidence: dict[str, Any] | None = None
    proposed_action: dict[str, Any] | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    retrieval: dict[str, Any] | None = None
    tool_results: list[dict[str, Any]] = field(default_factory=list)


def _config(conversation_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": conversation_id}}


def _build_result(cid: str, config: dict[str, Any], state: dict[str, Any]) -> TurnResult:
    graph = get_compiled_graph()
    snapshot = graph.get_state(config)
    awaiting = bool(snapshot.next) and _APPROVAL_NODE in snapshot.next

    retrieval = state.get("retrieval")
    # Trim the bulky assembled context out of the API surface.
    retrieval_view = (
        {k: v for k, v in retrieval.items() if k != "context"} if retrieval else None
    )

    if awaiting:
        return TurnResult(
            conversation_id=cid,
            status="awaiting_approval",
            outcome="awaiting_approval",
            proposed_action=state.get("proposed_action"),
            confidence=state.get("confidence"),
            usage=state.get("usage", {}),
            retrieval=retrieval_view,
            tool_results=state.get("tool_results", []),
        )

    return TurnResult(
        conversation_id=cid,
        status="completed",
        answer=state.get("answer"),
        outcome=state.get("outcome"),
        citations=state.get("citations", []),
        confidence=state.get("confidence"),
        usage=state.get("usage", {}),
        retrieval=retrieval_view,
        tool_results=state.get("tool_results", []),
    )


def run_turn(conversation_id: str | None, message: str) -> TurnResult:
    graph = get_compiled_graph()
    conv = store.get_or_create(conversation_id)
    cid = conv.id
    config = _config(cid)
    state = graph.invoke({"conversation_id": cid, "user_message": message}, config)
    return _build_result(cid, config, state)


def resume(conversation_id: str, approved: bool, note: str | None = None) -> TurnResult:
    graph = get_compiled_graph()
    if store.get(conversation_id) is None:
        raise KeyError(conversation_id)
    config = _config(conversation_id)
    snapshot = graph.get_state(config)
    if not snapshot.next or _APPROVAL_NODE not in snapshot.next:
        raise ValueError("No pending approval for this conversation")
    state = graph.invoke(
        Command(resume={"approved": approved, "note": note}), config
    )
    return _build_result(conversation_id, config, state)
