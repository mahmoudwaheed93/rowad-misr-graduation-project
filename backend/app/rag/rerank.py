from __future__ import annotations

import logging
from functools import lru_cache

from langchain_core.documents import Document

from app.core.config import settings

try:
    from sentence_transformers import CrossEncoder
except ImportError:  # pragma: no cover
    CrossEncoder = None  # type: ignore[assignment]

logger = logging.getLogger("aqar_ai.rerank")


@lru_cache(maxsize=1)
def _model() -> CrossEncoder:
    """Lazily load and cache the multilingual CrossEncoder reranker."""
    if CrossEncoder is None:
        raise ImportError("sentence-transformers is required for CrossEncoder reranking")

    if settings.EMBEDDING_LOCAL_ONLY:
        try:
            return CrossEncoder(
                settings.RERANK_MODEL,
                device=settings.EMBEDDING_DEVICE,
                local_files_only=True,
            )
        except TypeError:
            pass
    return CrossEncoder(settings.RERANK_MODEL, device=settings.EMBEDDING_DEVICE)


def rerank(query: str, docs: list[Document], top_k: int) -> list[Document]:
    """Rerank retrieved candidate Documents using CrossEncoder and return top_k."""
    if not docs or top_k <= 0:
        return []

    try:
        model = _model()
        pairs = [(query, doc.page_content or "") for doc in docs]
        scores = model.predict(pairs)
    except Exception as exc:
        logger.warning("Reranker unavailable (%s); keeping original retrieval order.", exc)
        return docs[:top_k]

    scored: list[tuple[float, Document]] = []
    for doc, raw_score in zip(docs, scores, strict=False):
        score_val = float(raw_score)
        meta = dict(doc.metadata or {})
        meta["relevance_score"] = round(score_val, 4)
        doc.metadata = meta
        scored.append((score_val, doc))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [doc for _, doc in scored[:top_k]]
