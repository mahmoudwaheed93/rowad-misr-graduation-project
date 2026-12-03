from __future__ import annotations

import argparse
import logging
from uuid import NAMESPACE_DNS, uuid5

from tqdm import tqdm

from app.core.config import settings
from app.rag.chunking import load_property_documents
from app.rag.ingestion import ingest_all_sources, resolve_data_path
from app.rag.vector_store import ensure_collection, get_vector_store, recreate_collection

logger = logging.getLogger("aqar_ai.indexing")


def index_properties(
    rebuild_json: bool = False,
    batch_size: int = 256,
    limit: int | None = None,
    recreate: bool = False,
) -> int:
    """Ingest (if needed), chunk, and batch-upsert property documents into Qdrant."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    if recreate:
        recreate_collection()
        from app.rag.retrieval import clear_property_snapshot_cache

        clear_property_snapshot_cache()
    else:
        ensure_collection()

    processed_path = resolve_data_path(settings.PROCESSED_JSON_PATH)
    if rebuild_json or not processed_path.exists():
        ingest_all_sources(limit=limit)

    documents = load_property_documents(chunk_long_descriptions=True)
    if limit is not None:
        documents = documents[:limit]

    if not documents:
        logger.warning("No property documents available to index.")
        return 0

    vector_store = get_vector_store()
    total_indexed = 0
    logger.info(
        "Indexing %d property document chunks into Qdrant collection '%s' (batch_size=%d)...",
        len(documents),
        settings.QDRANT_COLLECTION,
        batch_size,
    )

    for start in tqdm(range(0, len(documents), batch_size), desc="Upserting batches"):
        batch = documents[start : start + batch_size]
        ids = [
            str(
                uuid5(
                    NAMESPACE_DNS,
                    f"prop_{doc.metadata.get('chunk_id') or doc.metadata['property_id']}",
                )
            )
            for doc in batch
        ]
        vector_store.add_documents(documents=batch, ids=ids)
        total_indexed += len(batch)

    from app.rag.retrieval import clear_property_snapshot_cache

    clear_property_snapshot_cache()

    logger.info("Indexed %d chunks into Qdrant successfully.", total_indexed)
    return total_indexed


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Index Egyptian real estate documents into hybrid Qdrant vector store."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional max number of listings/chunks to process.",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Rebuild processed JSON from raw CSV before indexing.",
    )
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Delete and recreate the Qdrant collection before indexing.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=256,
        help="Qdrant upsert batch size (default: 256).",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    index_properties(
        rebuild_json=args.rebuild,
        batch_size=args.batch_size,
        limit=args.limit,
        recreate=args.recreate,
    )
