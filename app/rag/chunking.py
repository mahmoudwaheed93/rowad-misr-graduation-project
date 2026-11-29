import json
from pathlib import Path
from typing import List
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

PROCESSED_JSON_PATH = Path("data/processed/property_documents.json")


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 120) -> List[str]:
    """Split text into overlapping character chunks."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be >= 0 and smaller than chunk_size")
    if not text:
        return []

    chunks: List[str] = []
    step = chunk_size - overlap
    start = 0
    while start < len(text):
        chunks.append(text[start : start + chunk_size])
        if start + chunk_size >= len(text):
            break
        start += step
    return chunks


def _enrich_chunk_metadata(doc: Document, source_file: str, chunk_idx: int, total_chunks: int) -> Document:
    meta = dict(doc.metadata or {})
    url = str(meta.get("url") or "").strip()
    is_web = url.startswith("http://") or url.startswith("https://")
    prop_id = meta.get("property_id") or meta.get("id") or f"row_{chunk_idx}"

    meta.setdefault("source_type", "website" if is_web else "csv")
    if meta["source_type"] == "csv":
        meta.setdefault("source_file", source_file)
    meta["chunk_index"] = chunk_idx
    meta["total_chunks"] = total_chunks
    meta["chunk_id"] = f"{prop_id}::chunk_{chunk_idx}"
    meta["chunk_text"] = doc.page_content
    doc.metadata = meta
    return doc


def load_property_documents(
    json_path: Path = PROCESSED_JSON_PATH,
    chunk_long_descriptions: bool = True,
    max_chunk_size: int = 1200,
    chunk_overlap: int = 150,
) -> List[Document]:
    if not json_path.exists():
        raise FileNotFoundError(f"Processed JSON not found at {json_path.resolve()}. Run ingestion.py first.")

    with open(json_path, "r", encoding="utf-8") as f:
        raw_docs = json.load(f)

    source_file = str(json_path)
    docs: List[Document] = [
        Document(page_content=item["page_content"], metadata=dict(item["metadata"]))
        for item in raw_docs
    ]

    if not chunk_long_descriptions:
        return [_enrich_chunk_metadata(d, source_file, 0, 1) for d in docs]

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", "。", ".", "،", " ", ""],
    )

    chunked_docs: List[Document] = []
    for doc in docs:
        if len(doc.page_content) <= max_chunk_size:
            chunked_docs.append(_enrich_chunk_metadata(doc, source_file, 0, 1))
        else:
            header = (
                f"Title: {doc.metadata.get('title')} | "
                f"Location: {doc.metadata.get('location')} | "
                f"Price: {doc.metadata.get('price')} EGP\n"
            )
            sub_docs = splitter.create_documents([doc.page_content], metadatas=[dict(doc.metadata)])
            total = len(sub_docs)
            for idx, sub in enumerate(sub_docs):
                if not sub.page_content.startswith("Title:"):
                    sub.page_content = header + sub.page_content
                chunked_docs.append(_enrich_chunk_metadata(sub, source_file, idx, total))

    return chunked_docs
