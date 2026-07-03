"""Mock commerce backend.

Stands in for the order-management / payments system a real deployment would integrate.
Deterministic, in-memory, and seeded so demos and tests are reproducible. Replace the
methods here with calls to Shopify / Stripe / your OMS; the tool interface stays the same.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

_ORDER_RE = re.compile(r"^[A-Za-z0-9\-]{4,32}$")


@dataclass
class Order:
    order_id: str
    status: str
    placed_at: str
    total: float
    currency: str
    items: list[str]
    delivered_at: str | None = None
    refunded: bool = False


@dataclass
class Refund:
    refund_id: str
    order_id: str
    amount: float
    created_at: str


class CommerceBackend:
    def __init__(self) -> None:
        self._orders: dict[str, Order] = {}
        self._refunds: list[Refund] = []
        self._seed()

    def _seed(self) -> None:
        self._orders = {
            "ORD-1001": Order(
                order_id="ORD-1001",
                status="delivered",
                placed_at="2026-06-01T10:00:00Z",
                delivered_at="2026-06-05T14:00:00Z",
                total=49.99,
                currency="USD",
                items=["Wireless Mouse"],
            ),
            "ORD-1002": Order(
                order_id="ORD-1002",
                status="shipped",
                placed_at="2026-06-20T09:30:00Z",
                total=129.00,
                currency="USD",
                items=["Mechanical Keyboard"],
            ),
            "ORD-1003": Order(
                order_id="ORD-1003",
                status="delivered",
                placed_at="2026-03-01T08:00:00Z",
                delivered_at="2026-03-04T12:00:00Z",
                total=899.00,
                currency="USD",
                items=["4K Monitor"],
                refunded=True,
            ),
        }

    @staticmethod
    def validate_order_id(order_id: str) -> str:
        order_id = (order_id or "").strip().upper()
        if not _ORDER_RE.match(order_id):
            raise ValueError("order_id must be 4-32 alphanumeric characters")
        return order_id

    def get_order(self, order_id: str) -> Order | None:
        return self._orders.get(self.validate_order_id(order_id))

    def refund_eligibility(self, order: Order) -> tuple[bool, str]:
        if order.refunded:
            return False, "Order has already been refunded."
        if order.status not in {"delivered", "shipped"}:
            return False, f"Order status '{order.status}' is not refundable."
        if order.delivered_at:
            delivered = dt.datetime.fromisoformat(order.delivered_at.replace("Z", "+00:00"))
            age_days = (dt.datetime.now(tz=dt.UTC) - delivered).days
            if age_days > 30:
                return False, f"Return window expired ({age_days} days since delivery; limit 30)."
        return True, "Eligible for refund within the 30-day return window."

    def create_refund(self, order: Order) -> Refund:
        refund = Refund(
            refund_id=f"REF-{len(self._refunds) + 1:05d}",
            order_id=order.order_id,
            amount=order.total,
            created_at=dt.datetime.now(tz=dt.UTC).isoformat(),
        )
        order.refunded = True
        self._refunds.append(refund)
        return refund


@dataclass
class TicketStore:
    tickets: list[dict] = field(default_factory=list)

    def create(self, summary: str, conversation_id: str | None = None) -> dict:
        ticket = {
            "ticket_id": f"TKT-{len(self.tickets) + 1:05d}",
            "summary": summary,
            "conversation_id": conversation_id,
            "status": "open",
            "created_at": dt.datetime.now(tz=dt.UTC).isoformat(),
        }
        self.tickets.append(ticket)
        return ticket


# Process-wide singletons (a real deployment would inject DB-backed implementations).
commerce = CommerceBackend()
tickets = TicketStore()
