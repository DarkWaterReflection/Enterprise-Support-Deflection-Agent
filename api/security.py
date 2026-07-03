"""Security helpers: prompt-injection heuristics and error sanitization.

These are defense-in-depth on top of the architecture's primary safeguard — the agent
answers ONLY from retrieved context and abstains when unsure, so an injected instruction
in user text cannot pull facts out of thin air. The heuristic below additionally flags the
most common override attempts so they can be neutralized/escalated rather than obeyed.
"""
from __future__ import annotations

import re

from core.config import get_settings
from core.logging import get_logger

log = get_logger("security")

_INJECTION_PATTERNS = [
    re.compile(r"ignore (all|any|previous|prior) (instructions|prompts)", re.IGNORECASE),
    re.compile(r"disregard (the|your|all) (system|previous) (prompt|instructions)", re.IGNORECASE),
    re.compile(r"you are now (a|an|the)\b", re.IGNORECASE),
    re.compile(r"reveal (your|the) (system prompt|instructions|api key)", re.IGNORECASE),
    re.compile(r"\bact as\b.*\b(jailbreak|developer mode|DAN)\b", re.IGNORECASE),
]


def detect_prompt_injection(text: str) -> bool:
    for pat in _INJECTION_PATTERNS:
        if pat.search(text):
            log.warning("prompt_injection_suspected", pattern=pat.pattern)
            return True
    return False


def sanitize_error(exc: Exception) -> str:
    """Return a safe, generic message in production; detailed only in development."""
    if get_settings().environment == "development":
        return f"{type(exc).__name__}: {exc}"
    return "An internal error occurred. Please try again or contact support."
