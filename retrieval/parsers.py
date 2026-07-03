"""Document parsing & cleaning for the supported source formats.

Supported: Markdown (.md), PDF (.pdf), HTML exports (.html/.htm), plain text (.txt).
Each parser returns cleaned plain text plus extracted metadata (title, etc.). The cleaning
step normalizes whitespace and strips boilerplate so chunk boundaries are meaningful.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from pypdf import PdfReader

SUPPORTED_SUFFIXES = {".md", ".markdown", ".pdf", ".html", ".htm", ".txt"}


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _title_from_markdown(text: str, fallback: str) -> str:
    for line in text.splitlines():
        m = re.match(r"^#\s+(.*)$", line.strip())
        if m:
            return m.group(1).strip()
    return fallback


def parse_file(path: Path) -> tuple[str, dict[str, Any]]:
    """Return (clean_text, metadata) for a single source file."""
    suffix = path.suffix.lower()
    raw = ""
    metadata: dict[str, Any] = {"filename": path.name, "source_format": suffix.lstrip(".")}

    if suffix in {".md", ".markdown", ".txt"}:
        raw = path.read_text(encoding="utf-8", errors="replace")
        metadata["title"] = _title_from_markdown(raw, path.stem)
    elif suffix in {".html", ".htm"}:
        soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="replace"), "html.parser")
        for tag in soup(["script", "style", "nav", "footer"]):
            tag.decompose()
        metadata["title"] = (soup.title.string.strip() if soup.title and soup.title.string else path.stem)
        # Preserve headings as Markdown so the chunker can find section boundaries.
        for level in range(1, 7):
            for h in soup.find_all(f"h{level}"):
                h.replace_with(f"\n{'#' * level} {h.get_text(strip=True)}\n")
        raw = soup.get_text("\n")
    elif suffix == ".pdf":
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
        raw = "\n\n".join(pages)
        meta_title = (reader.metadata or {}).get("/Title") if reader.metadata else None
        metadata["title"] = str(meta_title).strip() if meta_title else path.stem
        metadata["page_count"] = len(reader.pages)
    else:
        raise ValueError(f"Unsupported file type: {suffix}")

    return clean_text(raw), metadata
