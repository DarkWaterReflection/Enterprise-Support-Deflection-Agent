"""ROI calculator.

Translates the deflection KPIs into a business case: tickets automated, support hours
saved, and estimated monthly cost savings. Inputs are configurable so a prospect can model
their own volume and labor cost during a demo.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from monitoring.metrics import compute_kpis


@dataclass
class ROIInputs:
    monthly_ticket_volume: int = 5000
    minutes_per_ticket: float = 8.0
    agent_hourly_cost_usd: float = 25.0
    # If omitted, the measured deflection rate is used.
    assumed_deflection_rate: float | None = None


@dataclass
class ROIResult:
    deflection_rate: float
    tickets_automated_per_month: int
    support_hours_saved_per_month: float
    labor_savings_usd_per_month: float
    estimated_ai_cost_usd_per_month: float
    net_savings_usd_per_month: float
    inputs: dict


def compute_roi(inputs: ROIInputs | None = None) -> ROIResult:
    inputs = inputs or ROIInputs()
    kpis = compute_kpis()

    deflection_rate = (
        inputs.assumed_deflection_rate
        if inputs.assumed_deflection_rate is not None
        else (kpis.deflection_rate or 0.65)  # sensible demo default before traffic accrues
    )

    tickets_automated = int(inputs.monthly_ticket_volume * deflection_rate)
    hours_saved = tickets_automated * (inputs.minutes_per_ticket / 60.0)
    labor_savings = hours_saved * inputs.agent_hourly_cost_usd

    # AI cost: extrapolate measured cost/conversation, fall back to a conservative estimate.
    per_conv = kpis.avg_cost_per_conversation_usd or 0.01
    ai_cost = tickets_automated * per_conv

    return ROIResult(
        deflection_rate=round(deflection_rate, 4),
        tickets_automated_per_month=tickets_automated,
        support_hours_saved_per_month=round(hours_saved, 1),
        labor_savings_usd_per_month=round(labor_savings, 2),
        estimated_ai_cost_usd_per_month=round(ai_cost, 2),
        net_savings_usd_per_month=round(labor_savings - ai_cost, 2),
        inputs=asdict(inputs),
    )
