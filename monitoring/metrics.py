"""KPI aggregation and Prometheus instrumentation.

Two surfaces:
  * Prometheus counters/histograms (scraped at ``GET /metrics``) for dashboards/alerting.
  * A computed KPI snapshot (``GET /metrics/kpis``) derived from the conversation store,
    matching the business objectives: deflection rate, escalation rate, refund automation
    rate, response time, token cost per conversation, average API latency.
"""
from __future__ import annotations

from dataclasses import dataclass

from prometheus_client import Counter, Histogram

from monitoring.store import store

# ----------------------------------------------------------------- prometheus
CONVERSATIONS = Counter("sda_conversations_total", "Total conversations", ["outcome"])
TOOL_CALLS = Counter("sda_tool_calls_total", "Tool calls", ["tool", "ok"])
INTERRUPTS = Counter("sda_interrupts_total", "Human-approval interrupts requested")
LLM_TOKENS = Counter("sda_llm_tokens_total", "LLM tokens", ["direction"])
LLM_COST = Counter("sda_llm_cost_usd_total", "LLM cost in USD")
CHAT_LATENCY = Histogram(
    "sda_chat_latency_seconds",
    "End-to-end /chat latency",
    buckets=(0.1, 0.25, 0.5, 1, 2, 4, 8, 16),
)
RETRIEVAL_LATENCY = Histogram(
    "sda_retrieval_latency_seconds",
    "Vector retrieval latency",
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1),
)
CONFIDENCE = Histogram(
    "sda_confidence_score",
    "Combined confidence score per answered turn",
    buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
)


@dataclass
class KPISnapshot:
    total_conversations: int
    deflected: int
    escalated: int
    abstained: int
    deflection_rate: float
    escalation_rate: float
    refund_automation_rate: float
    avg_cost_per_conversation_usd: float
    total_cost_usd: float
    total_tool_calls: int
    tool_failure_rate: float
    interrupts: int


def compute_kpis() -> KPISnapshot:
    terminal = {"deflected", "escalated", "abstained"}
    convs = [c for c in store.all() if c.outcome in terminal]
    total = len(convs)
    deflected = sum(1 for c in convs if c.outcome == "deflected")
    escalated = sum(1 for c in convs if c.outcome == "escalated")
    abstained = sum(1 for c in convs if c.outcome == "abstained")

    refunds_issued = sum(
        1
        for c in store.all()
        for e in c.events
        if e.type == "tool_call" and e.data.get("tool") == "issue_refund" and e.data.get("ok")
    )
    refund_attempts = sum(
        1
        for c in store.all()
        for e in c.events
        if e.type == "tool_call" and e.data.get("tool") == "issue_refund"
    )

    total_calls = sum(c.tool_calls for c in store.all())
    total_failures = sum(c.tool_failures for c in store.all())
    total_cost = sum(c.cost_usd for c in store.all())

    def rate(n: int, d: int) -> float:
        return round(n / d, 4) if d else 0.0

    return KPISnapshot(
        total_conversations=total,
        deflected=deflected,
        escalated=escalated,
        abstained=abstained,
        deflection_rate=rate(deflected, total),
        escalation_rate=rate(escalated + abstained, total),
        refund_automation_rate=rate(refunds_issued, refund_attempts),
        avg_cost_per_conversation_usd=round(total_cost / total, 6) if total else 0.0,
        total_cost_usd=round(total_cost, 6),
        total_tool_calls=total_calls,
        tool_failure_rate=rate(total_failures, total_calls),
        interrupts=sum(1 for c in store.all() if c.interrupted),
    )
