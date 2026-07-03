"""Tool framework: every tool gets validation, timeout, retries, logging, and a
structured response — uniformly, so the agent and the audit log treat all tools the same.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import asdict, dataclass, field
from typing import Any

from tenacity import retry, stop_after_attempt, wait_fixed

from core.config import get_settings
from core.logging import get_logger

log = get_logger("tools")
_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="tool")


@dataclass
class ToolResult:
    """Structured, serializable result returned by every tool."""

    tool: str
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    latency_ms: float = 0.0
    attempts: int = 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ToolError(Exception):
    """Raised by a tool for an unrecoverable, caller-facing failure."""


def run_with_policy(
    name: str,
    fn: Callable[..., dict[str, Any]],
    *args: Any,
    **kwargs: Any,
) -> ToolResult:
    """Execute ``fn`` with timeout + retry policy and wrap the outcome in a ToolResult."""
    settings = get_settings()
    started = time.perf_counter()
    attempts = {"n": 0}

    @retry(
        stop=stop_after_attempt(settings.tool_max_retries + 1),
        wait=wait_fixed(0.2),
        reraise=True,
    )
    def _attempt() -> dict[str, Any]:
        attempts["n"] += 1
        future = _executor.submit(fn, *args, **kwargs)
        try:
            return future.result(timeout=settings.tool_timeout_seconds)
        except FuturesTimeout as exc:
            raise ToolError(f"{name} timed out after {settings.tool_timeout_seconds}s") from exc

    try:
        data = _attempt()
        result = ToolResult(tool=name, ok=True, data=data, attempts=attempts["n"])
    except ToolError as exc:
        result = ToolResult(tool=name, ok=False, error=str(exc), attempts=attempts["n"])
    except Exception as exc:  # noqa: BLE001 - tools must never crash the agent
        result = ToolResult(
            tool=name, ok=False, error=f"{type(exc).__name__}: {exc}", attempts=attempts["n"]
        )

    result.latency_ms = round((time.perf_counter() - started) * 1000, 2)
    log.info(
        "tool_call",
        tool=name,
        ok=result.ok,
        attempts=result.attempts,
        latency_ms=result.latency_ms,
        error=result.error,
    )
    return result
