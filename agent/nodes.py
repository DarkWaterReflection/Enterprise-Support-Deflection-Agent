"""LangGraph nodes.

Flow:

    planner ─► retriever ─► tool_executor ─► decision ─┬─(approval)─► human_approval ─► responder ─► termination ─► END
                                                       └─(respond)──────────────────► responder ─► termination ─► END

Each node is a pure-ish function (state in, partial state out) that also writes to the
conversation/event store for the activity panel. Routing is done by edge functions that
read the state set by ``decision``.
"""
from __future__ import annotations

import re
from typing import Any

from langgraph.types import interrupt

from agent.llm import get_llm
from agent.prompts import ANSWER_SYSTEM, PLANNER_SYSTEM
from agent.state import AgentState
from core.config import get_settings
from core.logging import get_logger
from monitoring import metrics
from monitoring.pricing import llm_cost
from monitoring.store import store
from retrieval.confidence import assess_confidence
from retrieval.retriever import retrieve
from tools import SENSITIVE_TOOLS, execute_tool, list_tool_specs

log = get_logger("agent")

_ORDER_RE = re.compile(r"\b([A-Za-z]{2,}-?\d{3,}|ORD-\d+)\b", re.IGNORECASE)
# Explicit money-movement intent. NOTE: "return" is intentionally NOT here — a bare
# "how long to return an item?" is a policy question that must be answered from the KB,
# not treated as a refund request. "return" only implies a refund when paired with an
# order id (see _RETURN_KW usage in the planner).
_REFUND_KW = re.compile(r"\b(refund|money back|reimburse|chargeback)\b", re.IGNORECASE)
_RETURN_KW = re.compile(r"\b(return|send back|exchange)\b", re.IGNORECASE)
_ESCALATE_KW = re.compile(r"\b(human|agent|representative|speak to someone|real person|manager)\b", re.IGNORECASE)
_ORDER_KW = re.compile(r"\b(order|shipment|delivery|tracking|package|status)\b", re.IGNORECASE)
# A policy question ("How long does a refund take?") must be answered from the KB, not treated
# as a refund request. Only applies when no order id is given.
_QUESTION_START = re.compile(
    r"^\s*(how|what|when|where|which|who|why|is|are|do|does|can|could|will|would|should)\b",
    re.IGNORECASE,
)


def _account(state: AgentState, model: str, in_tok: int, out_tok: int) -> None:
    cost = llm_cost(model, in_tok, out_tok)
    cid = state["conversation_id"]
    store.record_usage(cid, in_tok, out_tok, cost)
    metrics.LLM_TOKENS.labels(direction="input").inc(in_tok)
    metrics.LLM_TOKENS.labels(direction="output").inc(out_tok)
    metrics.LLM_COST.inc(cost)
    u = state.setdefault("usage", {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0})
    u["input_tokens"] += in_tok
    u["output_tokens"] += out_tok
    u["cost_usd"] = round(u["cost_usd"] + cost, 6)


# --------------------------------------------------------------------------- planner
def planner(state: AgentState) -> dict[str, Any]:
    cid = state["conversation_id"]
    msg = state["user_message"]
    store.add_message(cid, "user", msg)
    store.add_event(cid, "user_message", {"content": msg})

    order_match = _ORDER_RE.search(msg)
    order_id = order_match.group(1).upper() if order_match else None
    escalate = bool(_ESCALATE_KW.search(msg))
    order_q = bool(_ORDER_KW.search(msg))
    # An explicit refund ask, OR a "return/exchange" ask that names an order, is a refund
    # request. A bare return/exchange question with no order id stays informational (RAG).
    refund = bool(_REFUND_KW.search(msg)) or (bool(_RETURN_KW.search(msg)) and order_id is not None)
    if refund and order_id is None and _QUESTION_START.search(msg):
        # Policy question about refunds: answer from the KB instead of asking for an order id.
        refund = False

    proposed_tools: list[dict[str, Any]] = []
    proposed_action: dict[str, Any] | None = None
    intent = "informational"

    if escalate:
        intent = "escalation_request"
    if order_id and (order_q or refund):
        proposed_tools.append({"name": "get_order_status", "input": {"order_id": order_id}})
    if refund:
        intent = "refund_request" if order_id else "refund_request_no_order"
        if order_id:
            proposed_tools.append(
                {"name": "check_refund_eligibility", "input": {"order_id": order_id}}
            )
            proposed_action = {"name": "issue_refund", "input": {"order_id": order_id}}

    # Optional LLM-driven tool augmentation (real tool-use). Heuristics remain the source of
    # truth for the sensitive refund decision; the LLM may only add read-only tools.
    llm = get_llm()
    if llm.available:
        plan = llm.plan_tools(PLANNER_SYSTEM, msg, list_tool_specs())
        if plan.input_tokens or plan.output_tokens:
            _account(state, plan.model, plan.input_tokens, plan.output_tokens)
        store.add_event(
            cid,
            "llm_plan",
            {
                "proposed": [c.name for c in plan.tool_calls],
                # sensitive tools the model asked for; code never runs these from the plan
                "blocked": [c.name for c in plan.tool_calls if c.name in SENSITIVE_TOOLS],
            },
        )
        for call in plan.tool_calls:
            if call.name in {"get_order_status", "check_refund_eligibility"}:
                if not any(t["name"] == call.name for t in proposed_tools):
                    proposed_tools.append({"name": call.name, "input": call.input})

    approval_required = proposed_action is not None and proposed_action["name"] in SENSITIVE_TOOLS
    plan_dict = {"intent": intent, "order_id": order_id, "proposed_tools": proposed_tools}
    store.add_event(cid, "plan", plan_dict)

    return {
        "plan": plan_dict,
        "proposed_action": proposed_action,
        "approval_required": approval_required,
        "approved": None,
        "tool_results": [],
    }


# -------------------------------------------------------------------------- retriever
def retriever(state: AgentState) -> dict[str, Any]:
    cid = state["conversation_id"]
    outcome = retrieve(state["user_message"])
    metrics.RETRIEVAL_LATENCY.observe(outcome.latency_ms / 1000.0)

    chunks = [
        {"text": c.text[:500], "score": round(c.score, 4), **c.citation} for c in outcome.chunks
    ]
    retrieval = {
        "chunks": chunks,
        "context": outcome.context,
        "top_score": round(outcome.top_score, 4),
        "mean_score": round(outcome.mean_score, 4),
        "n_chunks": len(chunks),
        "latency_ms": round(outcome.latency_ms, 2),
    }
    store.add_event(
        cid,
        "retrieval",
        {k: v for k, v in retrieval.items() if k != "context"},
    )
    return {"retrieval": retrieval}


# ----------------------------------------------------------------------- tool_executor
def tool_executor(state: AgentState) -> dict[str, Any]:
    cid = state["conversation_id"]
    conv = store.get(cid)
    results: list[dict[str, Any]] = []
    for tool in state.get("plan", {}).get("proposed_tools", []):
        result = execute_tool(tool["name"], tool["input"])
        results.append(result.to_dict())
        store.add_event(cid, "tool_call", result.to_dict())
        metrics.TOOL_CALLS.labels(tool=tool["name"], ok=str(result.ok).lower()).inc()
        if conv is not None:
            conv.tool_calls += 1
            if not result.ok:
                conv.tool_failures += 1
    return {"tool_results": results}


# ---------------------------------------------------------------------------- decision
def decision(state: AgentState) -> dict[str, Any]:
    """Confidence-gate the pre-answer state and flag whether human approval is needed."""
    cid = state["conversation_id"]
    r = state.get("retrieval", {})
    assessment = assess_confidence(
        top_score=r.get("top_score", 0.0),
        mean_score=r.get("mean_score", 0.0),
        n_relevant_chunks=r.get("n_chunks", 0),
        llm_self_score=None,  # preliminary gate; final gate happens in responder
    )
    conf = {
        "stage": "preliminary",
        "score": assessment.score,
        "should_answer": assessment.should_answer,
        "reason": assessment.reason,
        "components": {
            "retrieval": assessment.retrieval_component,
            "coverage": assessment.coverage_component,
            "llm": assessment.llm_component,
        },
    }
    store.add_event(cid, "confidence", conf)

    # Don't ask a human to approve a refund the eligibility check already rejected: answer with
    # the reason instead. If the check itself failed, keep the approval step (fail safe).
    if state.get("approval_required") and state.get("approved") is None:
        elig = next(
            (t for t in state.get("tool_results", []) if t.get("tool") == "check_refund_eligibility"),
            None,
        )
        if elig and elig.get("ok") and elig.get("data", {}).get("eligible") is False:
            store.add_event(cid, "approval_skipped", {"reason": elig["data"].get("reason")})
            return {"confidence": conf, "approval_required": False, "proposed_action": None}

    if state.get("approval_required") and state.get("approved") is None:
        action = state.get("proposed_action") or {}
        store.add_event(cid, "approval_request", action)
        metrics.INTERRUPTS.inc()
        conv = store.get(cid)
        if conv is not None:
            conv.interrupted = True
        store.set_outcome(cid, "awaiting_approval")
        return {"confidence": conf, "outcome": "awaiting_approval"}

    return {"confidence": conf}


def route_after_decision(state: AgentState) -> str:
    if state.get("approval_required") and state.get("approved") is None:
        return "approval"
    return "respond"


# ----------------------------------------------------------------------- human_approval
def human_approval(state: AgentState) -> dict[str, Any]:
    """Pause for a human decision, then execute the sensitive action if approved.

    Uses LangGraph's ``interrupt()``: on the first pass it raises to pause the run
    (persisting the pending action); ``POST /approve`` resumes with ``Command(resume=...)``
    and the node re-executes from the top, this time receiving the decision payload.
    """
    cid = state["conversation_id"]
    action = state.get("proposed_action") or {}

    decision = interrupt(
        {"action": action, "reason": "sensitive_action_requires_human_approval"}
    )
    if isinstance(decision, dict):
        approved = bool(decision.get("approved"))
        human_note = decision.get("note")
    else:
        approved = bool(decision)
        human_note = None

    if approved:
        result = execute_tool(action["name"], action.get("input", {}))
        results_delta = [result.to_dict()]
        store.add_event(cid, "tool_call", result.to_dict())
        metrics.TOOL_CALLS.labels(tool=action["name"], ok=str(result.ok).lower()).inc()
        conv = store.get(cid)
        if conv is not None:
            conv.tool_calls += 1
            if not result.ok:
                conv.tool_failures += 1
    else:
        results_delta = []

    store.add_event(
        cid,
        "approval_decision",
        {"action": action, "approved": approved, "note": human_note},
    )
    return {
        "tool_results": results_delta,
        "approved": approved,
        "approval_note": human_note or ("approved" if approved else "rejected"),
    }


# --------------------------------------------------------------------------- responder
def _summarize_tool_results(results: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for r in results:
        if not r.get("ok"):
            continue
        data = r.get("data", {})
        tool = r.get("tool")
        if tool == "get_order_status":
            lines.append(
                f"Order {data.get('order_id')} is currently '{data.get('status')}'"
                + (f", delivered {data.get('delivered_at')}" if data.get("delivered_at") else "")
                + f". Items: {', '.join(data.get('items', []))}."
            )
        elif tool == "check_refund_eligibility":
            verdict = "eligible" if data.get("eligible") else "not eligible"
            lines.append(f"Order {data.get('order_id')} is {verdict} for a refund: {data.get('reason')}")
        elif tool == "issue_refund":
            lines.append(
                f"A refund of {data.get('amount')} {data.get('currency')} has been issued "
                f"(ref {data.get('refund_id')})."
            )
        elif tool == "create_escalation_ticket":
            lines.append(f"Support ticket {data.get('ticket_id')} has been created for a specialist.")
    return "\n".join(lines)


def _auto_escalate(cid: str, summary: str) -> dict[str, Any]:
    result = execute_tool("create_escalation_ticket", {"summary": summary})
    store.add_event(cid, "tool_call", result.to_dict())
    store.add_event(cid, "escalation", result.to_dict())
    metrics.TOOL_CALLS.labels(tool="create_escalation_ticket", ok=str(result.ok).lower()).inc()
    conv = store.get(cid)
    if conv is not None:
        conv.tool_calls += 1
    return result.to_dict()


def responder(state: AgentState) -> dict[str, Any]:
    settings = get_settings()
    cid = state["conversation_id"]
    msg = state["user_message"]
    plan = state.get("plan", {})
    intent = plan.get("intent", "informational")
    results = state.get("tool_results", [])
    r = state.get("retrieval", {})
    citations = r.get("chunks", [])

    answer = ""
    outcome = "deflected"

    # 1) A sensitive action was approved/declined this turn.
    if state.get("approved") is not None and state.get("proposed_action"):
        if state.get("approved"):
            answer = _summarize_tool_results(results) or "Your request has been processed."
            outcome = "deflected"
        else:
            answer = (
                "A support specialist reviewed your refund request and was unable to approve it "
                "automatically. I've kept your case open for a human to follow up."
            )
            _auto_escalate(cid, f"Refund declined for: {msg}")
            outcome = "escalated"

    # 2) Explicit request for a human.
    elif intent == "escalation_request":
        _auto_escalate(cid, f"Customer requested a human: {msg}")
        answer = (
            "I'm connecting you with a human support specialist who can help further. "
            "They'll have the full context of this conversation."
        )
        outcome = "escalated"

    # 3) Refund requested but no order id provided.
    elif intent == "refund_request_no_order":
        answer = (
            "I can help with a refund — could you share your order id (for example ORD-1001)? "
            "I'll check eligibility right away."
        )
        outcome = "deflected"

    # 4) Order/refund-info turn answered purely from tool results.
    elif intent in {"order_status", "refund_request"} or any(
        x.get("tool") in {"get_order_status", "check_refund_eligibility"} for x in results
    ):
        summary = _summarize_tool_results(results)
        if summary:
            answer = summary
            if any(
                x.get("tool") == "check_refund_eligibility"
                and x.get("ok")
                and not x.get("data", {}).get("eligible")
                for x in results
            ):
                answer += (
                    '\n\nIf you think this is wrong, reply "talk to a human" and a specialist '
                    "will review it."
                )
            outcome = "deflected"
        else:
            answer = settings.abstain_message
            _auto_escalate(cid, f"Could not resolve order/refund query: {msg}")
            outcome = "escalated"

    # 5) Informational turn: RAG answer + final confidence gate.
    else:
        llm = get_llm()
        ans = llm.generate_answer(ANSWER_SYSTEM, r.get("context", ""), msg)
        if ans.input_tokens or ans.output_tokens:
            _account(state, ans.model, ans.input_tokens, ans.output_tokens)

        final = assess_confidence(
            top_score=r.get("top_score", 0.0),
            mean_score=r.get("mean_score", 0.0),
            n_relevant_chunks=r.get("n_chunks", 0),
            llm_self_score=ans.confidence,
        )
        final_conf = {
            "stage": "final",
            "score": final.score,
            "should_answer": final.should_answer,
            "reason": final.reason,
            "llm_self_score": round(ans.confidence, 4),
            "llm_error": ans.error,
            "draft_answer": ans.answer,  # what the model wrote, even if the gate withheld it
            "components": {
                "retrieval": final.retrieval_component,
                "coverage": final.coverage_component,
                "llm": final.llm_component,
            },
        }
        store.add_event(cid, "confidence", final_conf)
        metrics.CONFIDENCE.observe(final.score)

        if final.should_answer and ans.answer.strip():
            answer = ans.answer
            outcome = "deflected"
            # keep only the cited sources for a tidy citation list
            if ans.used_source_indices:
                citations = [
                    citations[i - 1] for i in ans.used_source_indices if 0 < i <= len(citations)
                ] or citations
        else:
            answer = settings.abstain_message
            _auto_escalate(cid, f"Low-confidence question routed to human: {msg}")
            outcome = "abstained"

    store.add_message(cid, "assistant", answer)
    store.add_event(cid, "response", {"answer": answer, "outcome": outcome})
    return {"answer": answer, "citations": citations, "outcome": outcome}


# ------------------------------------------------------------------------- termination
def termination(state: AgentState) -> dict[str, Any]:
    cid = state["conversation_id"]
    outcome = state.get("outcome", "deflected")
    store.set_outcome(cid, outcome)  # type: ignore[arg-type]
    metrics.CONVERSATIONS.labels(outcome=outcome).inc()
    log.info("conversation_complete", conversation_id=cid, outcome=outcome)
    return {}
