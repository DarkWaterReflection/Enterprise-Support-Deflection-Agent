"""Knowledge-base ingestion pipeline.

    parse -> clean -> extract metadata -> chunk -> embed -> index (Qdrant)

Runnable as a module for bulk loads:

    python -m retrieval.ingest --path ./docs/sample_kb [--recreate]

or called programmatically (the POST /ingest endpoint uses :func:`ingest_documents`).
"""
from __future__ import annotations

import argparse
import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.config import get_settings
from core.logging import get_logger
from embeddings import get_embedding_provider
from retrieval.chunking import chunk_document
from retrieval.parsers import SUPPORTED_SUFFIXES, parse_file
from vectorstore import get_vector_store

log = get_logger("ingest")


@dataclass
class IngestResult:
    documents: int
    chunks: int
    skipped: list[str]
    collection: str


def _file_metadata(path: Path, base: dict[str, Any], source_url: str | None) -> dict[str, Any]:
    md = dict(base)
    md["source_url"] = source_url or md.get("source_url")
    md["last_updated"] = dt.datetime.fromtimestamp(
        path.stat().st_mtime, tz=dt.UTC
    ).isoformat()
    return md


def ingest_paths(paths: list[Path], recreate: bool = False) -> IngestResult:
    settings = get_settings()
    embedder = get_embedding_provider()
    store = get_vector_store()
    if recreate:
        store.ensure_collection(recreate=True)

    files: list[Path] = []
    for p in paths:
        if p.is_dir():
            files.extend(f for f in p.rglob("*") if f.suffix.lower() in SUPPORTED_SUFFIXES)
        elif p.suffix.lower() in SUPPORTED_SUFFIXES:
            files.append(p)

    all_texts: list[str] = []
    all_payloads: list[dict[str, Any]] = []
    skipped: list[str] = []
    doc_count = 0

    for f in sorted(files):
        try:
            text, meta = parse_file(f)
            if not text.strip():
                skipped.append(f"{f.name}: empty after parsing")
                continue
            meta = _file_metadata(f, meta, source_url=None)
            chunks = chunk_document(
                text,
                base_metadata=meta,
                max_tokens=settings.chunk_tokens,
                overlap=settings.chunk_overlap_tokens,
            )
            for c in chunks:
                payload = dict(c.metadata)
                payload["text"] = c.text
                payload["embedding_model"] = embedder.model_name
                all_texts.append(c.text)
                all_payloads.append(payload)
            doc_count += 1
            log.info("parsed", file=f.name, chunks=len(chunks))
        except Exception as exc:  # noqa: BLE001 - report, don't abort the whole batch
            skipped.append(f"{f.name}: {exc}")
            log.warning("ingest_skip", file=f.name, error=str(exc))

    if all_texts:
        vectors = embedder.embed_documents(all_texts)
        store.upsert(vectors, all_payloads)

    return IngestResult(
        documents=doc_count,
        chunks=len(all_texts),
        skipped=skipped,
        collection=settings.qdrant_collection,
    )


def ingest_documents(
    documents: list[tuple[str, dict[str, Any]]], recreate: bool = False
) -> IngestResult:
    """Ingest in-memory documents: list of (text, metadata). Used by POST /ingest."""
    settings = get_settings()
    embedder = get_embedding_provider()
    store = get_vector_store()
    if recreate:
        store.ensure_collection(recreate=True)

    texts: list[str] = []
    payloads: list[dict[str, Any]] = []
    now = dt.datetime.now(tz=dt.UTC).isoformat()

    for text, meta in documents:
        meta = dict(meta)
        meta.setdefault("last_updated", now)
        meta.setdefault("title", meta.get("filename", "untitled"))
        for c in chunk_document(
            text,
            base_metadata=meta,
            max_tokens=settings.chunk_tokens,
            overlap=settings.chunk_overlap_tokens,
        ):
            payload = dict(c.metadata)
            payload["text"] = c.text
            payload["embedding_model"] = embedder.model_name
            texts.append(c.text)
            payloads.append(payload)

    if texts:
        store.upsert(embedder.embed_documents(texts), payloads)

    return IngestResult(
        documents=len(documents),
        chunks=len(texts),
        skipped=[],
        collection=settings.qdrant_collection,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest documents into the vector store.")
    parser.add_argument("--path", required=True, help="File or directory to ingest.")
    parser.add_argument("--recreate", action="store_true", help="Drop and rebuild the collection.")
    args = parser.parse_args()

    result = ingest_paths([Path(args.path)], recreate=args.recreate)
    print(
        f"Ingested {result.documents} documents -> {result.chunks} chunks "
        f"into '{result.collection}'."
    )
    if result.skipped:
        print("Skipped:")
        for s in result.skipped:
            print(f"  - {s}")


if __name__ == "__main__":
    main()
