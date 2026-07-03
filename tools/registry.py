"""The five support tools and the registry the agent calls them through.

Each tool: validates inputs, runs under the shared timeout/retry/logging policy, and
returns a structured ToolResult. Sensitive tools (refunds, escalations) are tagged so the
LangGraph HITL node can pause for human approval before they execute.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from core.config import get_settings
from retrieval.retriever import retrieve
from tools.backend import commerce, tickets
from tools.base import ToolError, ToolResult, run_with_policy

SENSITIVE_TOOLS: set[str] = set(get_settings().sensitive_tools)


# --------------------------------------------------------------------------- impls
def _search_kb(query: str) -> dict[str, Any]:
    if not query or not query.strip():
        raise ToolError("query must be a non-empty string")
    outcome = retrieve(query.strip())
    return {
        "query": query.strip(),
        "results": [
            {"text": c.text, "score": round(c.score, 4), **c.citation} for c in outcome.chunks
        ],
        "top_score": round(outcome.top_score, 4),
        "latency_ms": round(outcome.latency_ms, 2),
    }


def _get_order_status(order_id: str) -> dict[str, Any]:
    order = commerce.get_order(order_id)
    if order is None:
        raise ToolError(f"No order found with id '{order_id}'")
    return {
        "order_id": order.order_id,
        "status": order.status,
        "placed_at": order.placed_at,
        "delivered_at": order.delivered_at,
        "total": order.total,
        "currency": order.currency,
        "items": order.items,
    }


def _check_refund_eligibility(order_id: str) -> dict[str, Any]:
    order = commerce.get_order(order_id)
    if order is None:
        raise ToolError(f"No order found with id '{order_id}'")
    eligible, reason = commerce.refund_eligibility(order)
    return {
        "order_id": order.order_id,
        "eligible": eligible,
        "reason": reason,
        "refundable_amount": order.total if eligible else 0.0,
        "currency": order.currency,
    }


def _issue_refund(order_id: str) -> dict[str, Any]:
    order = commerce.get_order(order_id)
    if order is None:
        raise ToolError(f"No order found with id '{order_id}'")
    eligible, reason = commerce.refund_eligibility(order)
    if not eligible:
        raise ToolError(f"Refund denied: {reason}")
    refund = commerce.create_refund(order)
    return {
        "refund_id": refund.refund_id,
        "order_id": refund.order_id,
        "amount": refund.amount,
        "currency": order.currency,
        "created_at": refund.created_at,
    }


def _create_escalation_ticket(summary: str, conversation_id: str | None = None) -> dict[str, Any]:
    if not summary or len(summary.strip()) < 5:
        raise ToolError("summary must be at least 5 characters")
    ticket = tickets.create(summary.strip(), conversation_id=conversation_id)
    return ticket


# ------------------------------------------------------------------------- registry
_IMPL: dict[str, Callable[..., dict[str, Any]]] = {
    "search_kb": _search_kb,
    "get_order_status": _get_order_status,
    "check_refund_eligibility": _check_refund_eligibility,
    "issue_refund": _issue_refund,
    "create_escalation_ticket": _create_escalation_ticket,
}

# JSON-schema tool specs (Anthropic tool-use format) advertised to the LLM planner.
TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "search_kb",
        "description": "Search the company knowledge base for documentation relevant to a question. Use this to ground every factual answer.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "The search query."}},
            "required": ["query"],
        },
    },
    {
        "name": "get_order_status",
        "description": "Look up the current status, items, and dates for a customer order by its order id.",
        "input_schema": {
            "type": "object",
            "properties": {"order_id": {"type": "string", "description": "Order id, e.g. ORD-1001."}},
            "required": ["order_id"],
        },
    },
    {
        "name": "check_refund_eligibility",
        "description": "Determine whether an order is eligible for a refund and the refundable amount. Read-only.",
        "input_schema": {
            "type": "object",
            "properties": {"order_id": {"type": "string", "description": "Order id to check."}},
            "required": ["order_id"],
        },
    },
    {
        "name": "issue_refund",
        "description": "Issue a refund for an order. SENSITIVE: requires human approval before execution.",
        "input_schema": {
            "type": "object",
            "properties": {"order_id": {"type": "string", "description": "Order id to refund."}},
            "required": ["order_id"],
        },
    },
    {
        "name": "create_escalation_ticket",
        "description": "Create a support ticket to hand the conversation to a human specialist. SENSITIVE: requires human approval.",
        "input_schema": {
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "Concise summary of the issue for the human agent."}
            },
            "required": ["summary"],
        },
    },
]


def get_tool(name: str) -> Callable[..., dict[str, Any]]:
    if name not in _IMPL:
        raise KeyError(f"Unknown tool: {name}")
    return _IMPL[name]


def list_tool_specs() -> list[dict[str, Any]]:
    return TOOL_SPECS


def execute_tool(name: str, arguments: dict[str, Any]) -> ToolResult:
    """Validate, run under policy, and return a structured result. Never raises."""
    if name not in _IMPL:
        return ToolResult(tool=name, ok=False, error=f"Unknown tool: {name}")
    return run_with_policy(name, _IMPL[name], **(arguments or {}))
