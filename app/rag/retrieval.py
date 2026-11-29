from typing import List, Optional, Tuple
from langchain_core.documents import Document
from qdrant_client.http import models as rest
from app.rag.vector_store import get_vector_store


def build_qdrant_filter(
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    bedrooms: Optional[int] = None,
    min_area: Optional[float] = None,
    location_keyword: Optional[str] = None,
    property_type: Optional[str] = None,
) -> Optional[rest.Filter]:
    must_conditions = []

    if min_price is not None or max_price is not None:
        must_conditions.append(
            rest.FieldCondition(
                key="metadata.price",
                range=rest.Range(gte=min_price, lte=max_price),
            )
        )

    if bedrooms is not None:
        must_conditions.append(
            rest.FieldCondition(
                key="metadata.bedrooms",
                match=rest.MatchValue(value=bedrooms),
            )
        )

    if min_area is not None:
        must_conditions.append(
            rest.FieldCondition(
                key="metadata.area_sqm",
                range=rest.Range(gte=min_area),
            )
        )

    if location_keyword:
        must_conditions.append(
            rest.FieldCondition(
                key="metadata.location",
                match=rest.MatchText(text=location_keyword),
            )
        )

    if property_type:
        must_conditions.append(
            rest.FieldCondition(
                key="metadata.property_type",
                match=rest.MatchText(text=property_type),
            )
        )

    return rest.Filter(must=must_conditions) if must_conditions else None


def _deduplicate_docs(docs_with_scores: List[Tuple[Document, float]], limit: int) -> List[Document]:
    seen_keys = set()
    unique_docs: List[Document] = []
    for doc, score in docs_with_scores:
        meta = doc.metadata or {}
        key = str(meta.get("property_id") or meta.get("title") or doc.page_content[:80]).strip().lower()
        if key in seen_keys:
            continue
        seen_keys.add(key)
        url = str(meta.get("url") or "").strip()
        is_web = url.startswith("http://") or url.startswith("https://")
        meta.setdefault("source_type", "website" if is_web else "csv")
        if meta["source_type"] == "csv":
            meta.setdefault("source_file", "data/processed/property_documents.json")
            meta["url"] = None
            meta.setdefault("source", "CSV Dataset")
        meta.setdefault("chunk_id", f"{meta.get('property_id', 'prop')}::chunk_0")
        meta.setdefault("chunk_text", doc.page_content)
        meta["relevance_score"] = round(float(score), 4)
        doc.metadata = meta
        unique_docs.append(doc)
        if len(unique_docs) >= limit:
            break
    return unique_docs


def retrieve_properties(
    query: str,
    k: int = 5,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    bedrooms: Optional[int] = None,
    min_area: Optional[float] = None,
    location_keyword: Optional[str] = None,
    property_type: Optional[str] = None,
    score_threshold: Optional[float] = None,
) -> List[Document]:
    vector_store = get_vector_store()
    qdrant_filter = build_qdrant_filter(
        min_price=min_price,
        max_price=max_price,
        bedrooms=bedrooms,
        min_area=min_area,
        location_keyword=location_keyword,
        property_type=property_type,
    )

    # Fetch extra candidates so deduplication still yields up to k results
    fetch_k = max(k * 2, k)
    docs_with_scores = vector_store.similarity_search_with_score(
        query=query,
        k=fetch_k,
        filter=qdrant_filter,
        score_threshold=score_threshold,
    )

    # Graceful fallback: if strict filters matched nothing, relax to semantic search
    if not docs_with_scores and qdrant_filter is not None:
        docs_with_scores = vector_store.similarity_search_with_score(
            query=query,
            k=fetch_k,
            score_threshold=score_threshold,
        )

    return _deduplicate_docs(docs_with_scores, limit=k)
