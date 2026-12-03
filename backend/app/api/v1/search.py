from __future__ import annotations

import hashlib
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.config import settings
from app.core.deps import get_optional_user
from app.core.redis_client import cache_get_json, cache_set_json
from app.db.models import User
from app.rag.retrieval import doc_to_property, get_property, retrieve_properties
from app.schemas.contract import Property, SearchRequest, SearchResponse

logger = logging.getLogger("aqar_ai.search")

router = APIRouter(tags=["Search"])


def _search_cache_key(req: SearchRequest) -> str:
    normalized = {
        "query": req.query.strip().lower(),
        "transaction_type": req.transaction_type,
        "min_price": req.min_price,
        "max_price": req.max_price,
        "min_bedrooms": req.min_bedrooms,
        "min_area": req.min_area,
        "location_keyword": req.location_keyword.strip().lower() if req.location_keyword else None,
        "property_type": req.property_type.strip().lower() if req.property_type else None,
        "sources": sorted({s.strip().lower() for s in req.sources if s and s.strip()})
        if req.sources
        else None,
        "k": req.k,
    }
    digest = hashlib.sha256(
        json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return f"search:v2:{digest}"


@router.post("/search", response_model=SearchResponse)
def search_properties(
    req: SearchRequest,
    _user: User | None = Depends(get_optional_user),
) -> SearchResponse:
    """Search indexed Egyptian real-estate listings with Redis caching."""
    cache_key = _search_cache_key(req)

    if not req.include_live:
        cached_payload = cache_get_json(cache_key)
        if isinstance(cached_payload, dict) and isinstance(cached_payload.get("properties"), list):
            try:
                cached_props = [Property.model_validate(item) for item in cached_payload["properties"]]
                return SearchResponse(
                    query=req.query,
                    total=len(cached_props),
                    cached=True,
                    properties=cached_props,
                )
            except Exception:
                logger.warning("Ignoring malformed cached search payload for key=%s", cache_key)

    try:
        docs = retrieve_properties(
            query=req.query.strip(),
            k=req.k,
            min_price=req.min_price,
            max_price=req.max_price,
            min_bedrooms=req.min_bedrooms,
            min_area=req.min_area,
            location_keyword=req.location_keyword.strip() if req.location_keyword else None,
            property_type=req.property_type.strip() if req.property_type else None,
            sources=req.sources,
            transaction_type=req.transaction_type,
        )
        properties = [doc if isinstance(doc, Property) else doc_to_property(doc) for doc in docs]
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Property search failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Property search service is temporarily unavailable.",
        ) from exc

    if not req.include_live:
        cache_set_json(
            cache_key,
            {"properties": [prop.model_dump(mode="json") for prop in properties]},
            ttl_seconds=settings.CACHE_TTL_SECONDS,
        )

    return SearchResponse(
        query=req.query,
        total=len(properties),
        cached=False,
        properties=properties,
    )


@router.get("/properties/{property_id}", response_model=Property)
def get_property_detail(property_id: str) -> Property:
    """Fetch a single property listing by canonical property_id."""
    cleaned_id = property_id.strip()
    if not cleaned_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Property not found")

    try:
        prop = get_property(cleaned_id)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Property lookup failed for property_id=%s", cleaned_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Property lookup service is temporarily unavailable.",
        ) from exc

    if prop is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Property not found")

    return prop
