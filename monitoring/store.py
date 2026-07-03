"""In-memory conversation & event store.

Holds the full activity timeline per conversation (every prompt, retrieval, tool call,
confidence assessment, interruption) that powers the Agent Activity Panel and
``GET /conversation/{id}``, plus the aggregate counters the metrics/ROI endpoints read.

This is intentionally a single-process store for portability. For multi-replica production
swap the ``ConversationStore`` for a Redis/Postgres-backed implementation behind the same
interface — nothing else in the codebase needs to change.
"""
from __future__ import annotations

import datetime as dt
import threading
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

EventType = Literal[
    "user_message",
    "plan",
    "retrieval",
    "confidence",
    "tool_call",
    "approval_request",
    "approval_decision",
    "interrupt",
    "llm",
    "response",
    "escalation",
    "error",
]

Outcome = Literal["deflected", "escalated", "abstained", "pending", "awaiting_approval"]


def _now() -> str:
    return dt.datetime.now(tz=dt.UTC).isoformat()


@dataclass
class Event:
    type: EventType
    data: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=_now)


@dataclass
class Message:
    role: Literal["user", "assistant"]
    content: str
    timestamp: str = field(default_factory=_now)


@dataclass
class Conversation:
    id: str
    created_at: str = field(default_factory=_now)
    messages: list[Message] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    outcome: Outcome = "pending"
    # rolling totals across all turns of the conversation
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    tool_calls: int = 0
    tool_failures: int = 0
    interrupted: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["cost_usd"] = round(self.cost_usd, 6)
        return d


class ConversationStore:
    def __init__(self) -> None:
        self._conversations: dict[str, Conversation] = {}
        self._lock = threading.Lock()

    def create(self) -> Conversation:
        with self._lock:
            cid = uuid.uuid4().hex
            conv = Conversation(id=cid)
            self._conversations[cid] = conv
            return conv

    def get(self, conversation_id: str) -> Conversation | None:
        return self._conversations.get(conversation_id)

    def get_or_create(self, conversation_id: str | None) -> Conversation:
        if conversation_id and conversation_id in self._conversations:
            return self._conversations[conversation_id]
        if conversation_id:
            # Honor a client-supplied id (e.g. resumed after an approval round-trip).
            with self._lock:
                conv = Conversation(id=conversation_id)
                self._conversations[conversation_id] = conv
                return conv
        return self.create()

    def add_message(self, cid: str, role: str, content: str) -> None:
        with self._lock:
            self._conversations[cid].messages.append(Message(role=role, content=content))  # type: ignore[arg-type]

    def add_event(self, cid: str, etype: EventType, data: dict[str, Any]) -> None:
        with self._lock:
            self._conversations[cid].events.append(Event(type=etype, data=data))

    def record_usage(
        self, cid: str, input_tokens: int, output_tokens: int, cost_usd: float
    ) -> None:
        with self._lock:
            c = self._conversations[cid]
            c.input_tokens += input_tokens
            c.output_tokens += output_tokens
            c.cost_usd += cost_usd

    def set_outcome(self, cid: str, outcome: Outcome) -> None:
        with self._lock:
            self._conversations[cid].outcome = outcome

    def all(self) -> list[Conversation]:
        return list(self._conversations.values())


# Process-wide singleton.
store = ConversationStore()
