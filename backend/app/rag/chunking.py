from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import settings
from app.rag.ingestion import resolve_data_path, to_text
from app.rag.normalize import normalize_text


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 120) -> list[str]:
    """Split text into overlapping character windows."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than 0")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must satisfy 0 <= overlap < chunk_size")
    if not text:
        return []

    chunks: list[str] = []
    step = chunk_size - overlap
    start = 0
    while start < len(text):
        chunks.append(text[start : start + chunk_size])
        if start + chunk_size >= len(text):
            break
        start += step
    return chunks


def _build_chunk_document(
    raw_chunk_text: str,
    base_metadata: dict[str, Any],
    source_file: str,
    chunk_idx: int,
    total_chunks: int,
) -> Document:
    """Create a Document with normalized page_content while preserving display metadata."""
    meta = dict(base_metadata)
    url = str(meta.get("url") or "").strip()
    is_web = url.startswith(("http://", "https://"))
    prop_id = str(meta.get("property_id") or meta.get("id") or f"row_{chunk_idx}")

    meta["property_id"] = prop_id
    meta["source_type"] = "website" if is_web else "csv"
    if meta["source_type"] == "csv":
        meta["url"] = None
        if not meta.get("source_file"):
            meta["source_file"] = source_file
    else:
        meta["url"] = url
        meta.setdefault("source_file", None)

    meta["chunk_index"] = chunk_idx
    meta["total_chunks"] = total_chunks
    meta["chunk_id"] = f"{prop_id}::chunk_{chunk_idx}"
    meta["chunk_text"] = raw_chunk_text

    return Document(
        page_content=normalize_text(raw_chunk_text),
        metadata=meta,
    )


def load_property_documents(
    json_path: str | Path | None = None,
    chunk_long_descriptions: bool = True,
    max_chunk_size: int = 1200,
    chunk_overlap: int = 150,
) -> list[Document]:
    """Load processed JSON listings into normalized, chunk-enriched LangChain Documents."""
    resolved_path = resolve_data_path(json_path or settings.PROCESSED_JSON_PATH)
    if not resolved_path.exists():
        raise FileNotFoundError(f"Processed JSON not found at {resolved_path}. Run ingestion first.")

    with open(resolved_path, encoding="utf-8") as fh:
        raw_items = json.load(fh)

    source_file = str(resolved_path)
    splitter: RecursiveCharacterTextSplitter | None = None
    if chunk_long_descriptions:
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=max_chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", "。", ".", "،", " ", ""],
        )

    documents: list[Document] = []
    for item in raw_items:
        if "metadata" in item and isinstance(item["metadata"], dict):
            meta = dict(item["metadata"])
            raw_text = str(item.get("page_content") or to_text(meta))
        else:
            meta = dict(item)
            raw_text = to_text(meta)

        if splitter is None or len(raw_text) <= max_chunk_size:
            documents.append(_build_chunk_document(raw_text, meta, source_file, 0, 1))
            continue

        header = (
            f"Title: {meta.get('title') or 'Property Listing'} | "
            f"Location: {meta.get('location') or 'Egypt'} | "
            f"Price: {meta.get('price')} EGP\n"
        )
        split_texts = splitter.split_text(raw_text)
        total = len(split_texts)
        for idx, sub_text in enumerate(split_texts):
            if not sub_text.startswith("Title:"):
                sub_text = header + sub_text
            documents.append(_build_chunk_document(sub_text, meta, source_file, idx, total))

    return documents
