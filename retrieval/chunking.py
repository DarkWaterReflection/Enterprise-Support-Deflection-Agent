"""Token-aware, structure-aware chunking.

We chunk to ~500 tokens with ~50 tokens of overlap (configurable). Chunks respect document
structure: we split on Markdown/heading boundaries first, then pack sections into
token-bounded windows so a chunk rarely straddles two unrelated topics. Each chunk carries
the heading path as ``section`` metadata for citation.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import tiktoken

_ENC = tiktoken.get_encoding("cl100k_base")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def count_tokens(text: str) -> int:
    return len(_ENC.encode(text))


@dataclass
class Chunk:
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class _Section:
    heading: str
    text: str


def _split_into_sections(text: str) -> list[_Section]:
    """Split on Markdown headings, keeping the heading trail as section context."""
    sections: list[_Section] = []
    current_heading = ""
    buffer: list[str] = []

    def flush() -> None:
        body = "\n".join(buffer).strip()
        if body:
            sections.append(_Section(heading=current_heading, text=body))

    for line in text.splitlines():
        m = _HEADING.match(line)
        if m:
            flush()
            buffer = []
            current_heading = m.group(2).strip()
        else:
            buffer.append(line)
    flush()

    if not sections:
        sections.append(_Section(heading="", text=text.strip()))
    return sections


def _pack(text: str, max_tokens: int, overlap: int) -> list[str]:
    """Pack a single section's text into token-bounded windows with overlap."""
    tokens = _ENC.encode(text)
    if len(tokens) <= max_tokens:
        return [text]
    windows: list[str] = []
    step = max(1, max_tokens - overlap)
    for start in range(0, len(tokens), step):
        window = tokens[start : start + max_tokens]
        if not window:
            break
        windows.append(_ENC.decode(window))
        if start + max_tokens >= len(tokens):
            break
    return windows


def chunk_document(
    text: str,
    base_metadata: dict[str, Any],
    max_tokens: int = 500,
    overlap: int = 50,
) -> list[Chunk]:
    """Produce overlapping, section-tagged chunks from a cleaned document."""
    chunks: list[Chunk] = []
    for section in _split_into_sections(text):
        for piece in _pack(section.text, max_tokens, overlap):
            md = dict(base_metadata)
            md["section"] = section.heading or base_metadata.get("title", "")
            md["token_count"] = count_tokens(piece)
            chunks.append(Chunk(text=piece, metadata=md))
    return chunks
