from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status

from app.core.config import settings
from app.core.redis_client import cache_get_json, cache_set_json
from app.rag.retrieval import evaluate_property, get_location_price_stats, get_market_stats
from app.schemas.contract import (
    EvaluatePropertyOut,
    EvaluatePropertyRequest,
    LocationPriceStatsOut,
    MarketStatsOut,
)

logger = logging.getLogger("aqar_ai.stats")

router = APIRouter(prefix="/stats", tags=["Market Stats"])


@router.get("", response_model=MarketStatsOut)
def market_stats(transaction_type: Literal["sale", "rent"] = "sale") -> MarketStatsOut:
    """Return overall indexed real-estate market statistics with Redis caching."""
    cache_key = f"stats:market:v2:{transaction_type}"
    cached = cache_get_json(cache_key)
    if isinstance(cached, dict):
        try:
            return MarketStatsOut.model_validate(cached)
        except Exception:
            logger.warning("Ignoring malformed cached market stats payload")

    try:
        stats = get_market_stats(transaction_type=transaction_type)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to compute market stats")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Market statistics service is temporarily unavailable.",
        ) from exc

    cache_set_json(
        cache_key,
        stats.model_dump(mode="json"),
        ttl_seconds=settings.CACHE_TTL_SECONDS,
    )
    return stats


@router.get("/price", response_model=LocationPriceStatsOut)
def location_price_stats(
    location: str = Query(..., min_length=2, max_length=120),
    property_type: str | None = Query(default=None, max_length=80),
    transaction_type: Literal["sale", "rent"] = "sale",
) -> LocationPriceStatsOut:
    """Return price distribution metrics for an Egyptian location and optional property type."""
    cleaned_location = location.strip()
    if len(cleaned_location) < 2:
        raise HTTPException(status_code=422, detail="location must be at least 2 characters")
    cleaned_type = property_type.strip() if property_type and property_type.strip() else None

    try:
        return get_location_price_stats(
            cleaned_location,
            property_type=cleaned_type,
            transaction_type=transaction_type,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to compute location price stats for location=%s", cleaned_location)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Location price statistics service is temporarily unavailable.",
        ) from exc


@router.post("/evaluate", response_model=EvaluatePropertyOut)
def evaluate_listing(req: EvaluatePropertyRequest) -> EvaluatePropertyOut:
    """Evaluate whether an asking price is fair compared to indexed market comparables."""
    try:
        return evaluate_property(req)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to evaluate property for location=%s", req.location)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Property valuation service is temporarily unavailable.",
        ) from exc
