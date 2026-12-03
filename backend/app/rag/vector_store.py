from __future__ import annotations

import atexit
import logging
from functools import lru_cache
from pathlib import Path

from langchain_qdrant import FastEmbedSparse, QdrantVectorStore, RetrievalMode
from qdrant_client import QdrantClient
from qdrant_client.http import models as rest

from app.core.config import settings
from app.rag.embeddings import get_embedding_model

logger = logging.getLogger("aqar_ai.vector_store")

DENSE = "dense"
SPARSE = "sparse"

_PAYLOAD_INDEXES: tuple[tuple[str, rest.PayloadSchemaType], ...] = (
    ("metadata.price", rest.PayloadSchemaType.FLOAT),
    ("metadata.area_sqm", rest.PayloadSchemaType.FLOAT),
    ("metadata.bedrooms", rest.PayloadSchemaType.INTEGER),
    ("metadata.property_type", rest.PayloadSchemaType.TEXT),
    ("metadata.property_id", rest.PayloadSchemaType.KEYWORD),
    ("metadata.location", rest.PayloadSchemaType.TEXT),
    ("metadata.source", rest.PayloadSchemaType.KEYWORD),
    ("metadata.transaction_type", rest.PayloadSchemaType.KEYWORD),
    ("metadata.price_period", rest.PayloadSchemaType.KEYWORD),
)


@lru_cache(maxsize=1)
def get_qdrant_client() -> QdrantClient:
    """Return a cached Qdrant client configured from settings and closed cleanly on exit."""
    qdrant_url = (settings.QDRANT_URL or "").strip()
    if qdrant_url:
        client = QdrantClient(url=qdrant_url)
    else:
        local_path = settings.QDRANT_LOCAL_PATH
        if local_path != ":memory:":
            Path(local_path).mkdir(parents=True, exist_ok=True)
        client = QdrantClient(path=local_path)

    atexit.register(client.close)
    return client


@lru_cache(maxsize=1)
def get_sparse() -> FastEmbedSparse | None:
    """Return a cached BM25 sparse embedding model, or None if unavailable offline."""
    try:
        return FastEmbedSparse(model_name="Qdrant/bm25")
    except Exception as exc:
        logger.warning(
            "FastEmbedSparse(Qdrant/bm25) unavailable (%s); falling back to dense-only retrieval.",
            exc,
        )
        return None


def _collection_exists(client: QdrantClient, collection_name: str) -> bool:
    if hasattr(client, "collection_exists"):
        return bool(client.collection_exists(collection_name))
    existing = [col.name for col in client.get_collections().collections]
    return collection_name in existing


def _create_payload_indexes(client: QdrantClient, collection_name: str) -> None:
    for field_name, field_schema in _PAYLOAD_INDEXES:
        try:
            client.create_payload_index(
                collection_name=collection_name,
                field_name=field_name,
                field_schema=field_schema,
            )
        except Exception as exc:
            logger.debug(
                "Skipping payload index %s on %s: %s",
                field_name,
                collection_name,
                exc,
            )


def ensure_collection(
    client: QdrantClient | None = None,
    collection_name: str | None = None,
) -> None:
    """Ensure the hybrid dense+sparse Qdrant collection and payload indexes exist."""
    active_client = client or get_qdrant_client()
    target_collection = collection_name or settings.QDRANT_COLLECTION

    if not _collection_exists(active_client, target_collection):
        try:
            sparse_params = rest.SparseVectorParams(
                index=rest.SparseIndexParams(on_disk=False),
                modifier=rest.Modifier.IDF,
            )
        except Exception:
            sparse_params = rest.SparseVectorParams()

        active_client.create_collection(
            collection_name=target_collection,
            vectors_config={
                DENSE: rest.VectorParams(
                    size=settings.EMBEDDING_DIM,
                    distance=rest.Distance.COSINE,
                )
            },
            sparse_vectors_config={SPARSE: sparse_params},
        )
        logger.info(
            "Created Qdrant hybrid collection '%s' (dim=%d)",
            target_collection,
            settings.EMBEDDING_DIM,
        )

    _create_payload_indexes(active_client, target_collection)


ensure_collection_exists = ensure_collection


def recreate_collection(collection_name: str | None = None) -> None:
    """Delete and recreate the hybrid Qdrant collection from scratch."""
    client = get_qdrant_client()
    target_collection = collection_name or settings.QDRANT_COLLECTION
    if _collection_exists(client, target_collection):
        client.delete_collection(collection_name=target_collection)
        logger.info("Deleted existing Qdrant collection '%s'", target_collection)
    ensure_collection(client=client, collection_name=target_collection)


def get_vector_store(collection_name: str | None = None) -> QdrantVectorStore:
    """Return a hybrid QdrantVectorStore configured with dense + sparse (or dense fallback)."""
    client = get_qdrant_client()
    target_collection = collection_name or settings.QDRANT_COLLECTION
    ensure_collection(client=client, collection_name=target_collection)

    embeddings = get_embedding_model()
    sparse = get_sparse()
    if sparse is not None:
        return QdrantVectorStore(
            client=client,
            collection_name=target_collection,
            embedding=embeddings,
            sparse_embedding=sparse,
            retrieval_mode=RetrievalMode.HYBRID,
            vector_name=DENSE,
            sparse_vector_name=SPARSE,
        )

    return QdrantVectorStore(
        client=client,
        collection_name=target_collection,
        embedding=embeddings,
        retrieval_mode=RetrievalMode.DENSE,
        vector_name=DENSE,
    )
