from __future__ import annotations

import json
import logging
import statistics
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from langchain_core.documents import Document
from qdrant_client.http import models as rest

from app.core.config import settings
from app.rag.ingestion import _clean_number, resolve_data_path
from app.rag.normalize import expand_location_aliases, normalize_text
from app.rag.rerank import rerank
from app.rag.vector_store import get_qdrant_client, get_vector_store
from app.schemas.contract import (
    EvaluatePropertyOut,
    EvaluatePropertyRequest,
    LocationPriceStatsOut,
    LocationStatsSummary,
    MarketStatsOut,
    Property,
)

logger = logging.getLogger("aqar_ai.retrieval")

_PROPERTY_SNAPSHOT_TTL_SECONDS = 60.0
_property_snapshot_lock = threading.Lock()
_property_snapshot: tuple[float, list[Property]] | None = None


def build_qdrant_filter(
    min_price: float | None = None,
    max_price: float | None = None,
    min_bedrooms: int | None = None,
    min_area: float | None = None,
    location_keyword: str | None = None,
    property_type: str | None = None,
    sources: list[str] | None = None,
    transaction_type: str | None = None,
) -> rest.Filter | None:
    """Build a strict Qdrant payload filter with bilingual location alias expansion."""
    must_conditions: list[rest.Condition] = []

    if min_price is not None or max_price is not None:
        must_conditions.append(
            rest.FieldCondition(
                key="metadata.price",
                range=rest.Range(gte=min_price, lte=max_price),
            )
        )

    if min_bedrooms is not None:
        must_conditions.append(
            rest.FieldCondition(
                key="metadata.bedrooms",
                range=rest.Range(gte=min_bedrooms),
            )
        )

    if min_area is not None:
        must_conditions.append(
            rest.FieldCondition(
                key="metadata.area_sqm",
                range=rest.Range(gte=min_area),
            )
        )

    if location_keyword and location_keyword.strip():
        aliases = expand_location_aliases(location_keyword)
        if len(aliases) > 1:
            must_conditions.append(
                rest.Filter(
                    should=[
                        rest.FieldCondition(
                            key="metadata.location",
                            match=rest.MatchText(text=alias),
                        )
                        for alias in aliases
                    ]
                )
            )
        elif len(aliases) == 1:
            must_conditions.append(
                rest.FieldCondition(
                    key="metadata.location",
                    match=rest.MatchText(text=aliases[0]),
                )
            )

    if property_type and property_type.strip():
        must_conditions.append(
            rest.FieldCondition(
                key="metadata.property_type",
                match=rest.MatchText(text=property_type.strip()),
            )
        )

    if sources:
        clean_sources = [str(s).strip() for s in sources if s and str(s).strip()]
        if clean_sources:
            must_conditions.append(
                rest.FieldCondition(
                    key="metadata.source",
                    match=rest.MatchAny(any=clean_sources),
                )
            )

    if transaction_type in {"sale", "rent"}:
        period = "monthly" if transaction_type == "rent" else "one_time"
        must_conditions.append(
            rest.FieldCondition(
                key="metadata.transaction_type",
                match=rest.MatchValue(value=transaction_type),
            )
        )
        must_conditions.append(
            rest.FieldCondition(
                key="metadata.price_period",
                match=rest.MatchValue(value=period),
            )
        )

    return rest.Filter(must=must_conditions) if must_conditions else None


def _deduplicate_docs(docs_with_scores: list[tuple[Document, float]]) -> list[Document]:
    """Deduplicate retrieved chunk documents by property_id while normalizing provenance."""
    seen_keys: set[str] = set()
    unique_docs: list[Document] = []

    for doc, score in docs_with_scores:
        meta = dict(doc.metadata or {})
        prop_id = str(meta.get("property_id") or meta.get("id") or "").strip()
        dedup_key = (prop_id or str(meta.get("title") or doc.page_content[:80])).strip().lower()
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        url = str(meta.get("url") or "").strip()
        is_web = url.startswith(("http://", "https://"))
        meta["source_type"] = "website" if is_web else "csv"
        if meta["source_type"] == "csv":
            meta["url"] = None
            meta.setdefault("source_file", settings.PROCESSED_JSON_PATH)
            meta.setdefault("source", settings.DEFAULT_SOURCE)
        else:
            meta["url"] = url
            meta.setdefault("source_file", None)

        if prop_id:
            meta["property_id"] = prop_id
            meta.setdefault("chunk_id", f"{prop_id}::chunk_0")
        else:
            meta.setdefault("chunk_id", "prop::chunk_0")

        meta.setdefault("chunk_text", doc.page_content)
        meta["relevance_score"] = round(float(score), 4)
        doc.metadata = meta
        unique_docs.append(doc)

    return unique_docs


def _run_similarity_search(
    store: Any,
    query: str,
    pool: int,
    flt: rest.Filter | None,
) -> list[tuple[Document, float]]:
    """Query a QdrantVectorStore (or test mock) without silently dropping filters."""
    if hasattr(store, "similarity_search_with_score"):
        try:
            if flt is not None:
                return list(store.similarity_search_with_score(query, k=pool, filter=flt))
            try:
                return list(store.similarity_search_with_score(query, k=pool, filter=None))
            except TypeError:
                return list(store.similarity_search_with_score(query, k=pool))
        except (AttributeError, NotImplementedError):
            pass

    if flt is not None:
        docs = store.similarity_search(query, k=pool, filter=flt)
    else:
        try:
            docs = store.similarity_search(query, k=pool, filter=None)
        except TypeError:
            docs = store.similarity_search(query, k=pool)
    return [(doc, 1.0) for doc in docs]


def retrieve_properties(
    query: str,
    k: int = 6,
    min_price: float | None = None,
    max_price: float | None = None,
    min_bedrooms: int | None = None,
    min_area: float | None = None,
    location_keyword: str | None = None,
    property_type: str | None = None,
    sources: list[str] | None = None,
    transaction_type: str | None = None,
) -> list[Document]:
    """Run hybrid retrieval with strict Qdrant filters and optional CrossEncoder reranking."""
    if k <= 0:
        return []

    q = normalize_text(query) or query
    flt = build_qdrant_filter(
        min_price=min_price,
        max_price=max_price,
        min_bedrooms=min_bedrooms,
        min_area=min_area,
        location_keyword=location_keyword,
        property_type=property_type,
        sources=sources,
        transaction_type=transaction_type,
    )
    store = get_vector_store()
    pool = k * 4 if settings.RERANK_ENABLED else k
    max_pool = min(max(k * 10, pool), 200)
    deduped: list[Document] = []
    while True:
        docs_with_scores = _run_similarity_search(store, q, pool=pool, flt=flt)
        deduped = _deduplicate_docs(docs_with_scores)
        if len(deduped) >= k or len(docs_with_scores) < pool or pool >= max_pool:
            break
        pool = min(max_pool, pool * 2)

    if settings.RERANK_ENABLED and deduped:
        return rerank(q, deduped, top_k=k)
    return deduped[:k]


def _payload_to_property(meta: dict[str, Any], page_content: str = "") -> Property:
    """Convert raw Qdrant/JSON/Document metadata into a validated Property model."""
    prop_id = str(meta.get("property_id") or meta.get("id") or "unknown").strip() or "unknown"
    raw_url = str(meta.get("url") or "").strip()
    is_web = raw_url.startswith(("http://", "https://"))
    source_type = "website" if is_web else "csv"

    score_raw = meta.get("relevance_score")
    relevance_score = float(score_raw) if score_raw is not None else None

    return Property(
        property_id=prop_id,
        title=str(meta.get("title") or "Property Listing"),
        transaction_type=meta.get("transaction_type") or "unknown",
        price_period=meta.get("price_period") or "unknown",
        property_type=meta.get("property_type") or None,
        location=meta.get("location") or None,
        price=_clean_number(meta.get("price")),
        area_sqm=_clean_number(meta.get("area_sqm")),
        bedrooms=_clean_number(meta.get("bedrooms"), as_int=True),
        bathrooms=_clean_number(meta.get("bathrooms"), as_int=True),
        payment_method=meta.get("payment_method") or None,
        amenities=meta.get("amenities") or [],
        description=meta.get("description") or None,
        url=raw_url if is_web else None,
        source=str(meta.get("source") or "Unknown"),
        source_type=source_type,
        source_file=(meta.get("source_file") or settings.PROCESSED_JSON_PATH)
        if source_type == "csv"
        else None,
        chunk_id=meta.get("chunk_id") or f"{prop_id}::chunk_0",
        chunk_text=meta.get("chunk_text") or page_content or None,
        relevance_score=relevance_score,
        scraped_at=meta.get("scraped_at") or None,
        price_per_sqm=_clean_number(meta.get("price_per_sqm")),
    )


def doc_to_property(doc: Document) -> Property:
    """Convert a retrieved LangChain Document into a canonical Property schema."""
    return _payload_to_property(dict(doc.metadata or {}), page_content=doc.page_content or "")


def _extract_point_property(payload: dict[str, Any]) -> Property:
    meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else payload
    page_content = str(payload.get("page_content") or "")
    return _payload_to_property(dict(meta), page_content=page_content)


def _load_properties_from_json(limit: int | None = None) -> list[Property]:
    json_path = resolve_data_path(settings.PROCESSED_JSON_PATH)
    if not json_path.exists():
        return []

    try:
        with open(json_path, encoding="utf-8") as fh:
            raw_items = json.load(fh)
    except Exception as exc:
        logger.warning("Failed to read processed JSON fallback %s: %s", json_path, exc)
        return []

    seen: set[str] = set()
    props: list[Property] = []
    for item in raw_items:
        prop = _extract_point_property(item)
        key = prop.property_id.lower()
        if key in seen:
            continue
        seen.add(key)
        props.append(prop)
        if limit is not None and len(props) >= limit:
            break
    return props


def get_property(property_id: str) -> Property | None:
    """Fetch a single property by property_id from Qdrant scroll, falling back to processed JSON."""
    pid = (property_id or "").strip()
    if not pid:
        return None

    try:
        client = get_qdrant_client()
        flt = rest.Filter(
            must=[
                rest.FieldCondition(
                    key="metadata.property_id",
                    match=rest.MatchValue(value=pid),
                )
            ]
        )
        points, _ = client.scroll(
            collection_name=settings.QDRANT_COLLECTION,
            scroll_filter=flt,
            limit=1,
            with_payload=True,
            with_vectors=False,
        )
        if points and points[0].payload:
            return _extract_point_property(dict(points[0].payload))
    except Exception as exc:
        logger.debug("Qdrant get_property lookup failed for %s: %s", pid, exc)

    json_path = resolve_data_path(settings.PROCESSED_JSON_PATH)
    if json_path.exists():
        for prop in _load_properties_from_json():
            if prop.property_id == pid:
                return prop

    return None


def _read_all_indexed_properties(limit: int | None = None) -> list[Property]:
    """Load unique indexed properties from Qdrant scroll, or processed JSON if Qdrant is empty/unavailable."""
    if limit is not None and limit <= 0:
        return []

    seen: set[str] = set()
    props: list[Property] = []
    scroll_failed = False

    try:
        client = get_qdrant_client()
        offset: Any = None
        batch_limit = min(500, limit) if limit is not None else 500

        while limit is None or len(props) < limit:
            points, next_offset = client.scroll(
                collection_name=settings.QDRANT_COLLECTION,
                offset=offset,
                limit=batch_limit,
                with_payload=True,
                with_vectors=False,
            )
            if not points:
                break
            for point in points:
                if not point.payload:
                    continue
                prop = _extract_point_property(dict(point.payload))
                key = prop.property_id.lower()
                if key in seen:
                    continue
                seen.add(key)
                props.append(prop)
                if limit is not None and len(props) >= limit:
                    break
            if next_offset is None:
                break
            offset = next_offset
    except Exception as exc:
        scroll_failed = True
        logger.debug("Qdrant scroll unavailable (%s); checking processed JSON fallback.", exc)

    if props and not scroll_failed:
        return props

    json_props = _load_properties_from_json(limit=limit)
    if json_props:
        return json_props
    if scroll_failed and props:
        raise RuntimeError("Qdrant scroll failed before the full listing corpus could be read")
    return props


def clear_property_snapshot_cache() -> None:
    """Invalidate the short-lived full-corpus snapshot after a reindex."""
    global _property_snapshot
    with _property_snapshot_lock:
        _property_snapshot = None


def _load_all_indexed_properties(limit: int | None = None) -> list[Property]:
    """Load all unique listings, caching the full-corpus snapshot briefly per process."""
    global _property_snapshot
    if limit is not None:
        return _read_all_indexed_properties(limit=limit)

    now = time.monotonic()
    with _property_snapshot_lock:
        if _property_snapshot is not None:
            loaded_at, props = _property_snapshot
            if now - loaded_at < _PROPERTY_SNAPSHOT_TTL_SECONDS:
                return list(props)
        props = _read_all_indexed_properties()
        _property_snapshot = (time.monotonic(), list(props))
        return list(props)


def _percentile(sorted_vals: list[float], q: float) -> float | None:
    """Compute a linearly interpolated percentile on an already-sorted non-empty list."""
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    pos = q * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return round(sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo]), 2)


def _mean_or_none(vals: list[float]) -> float | None:
    return round(statistics.mean(vals), 2) if vals else None


def _median_or_none(vals: list[float]) -> float | None:
    return round(statistics.median(vals), 2) if vals else None


def _sample_confidence(count: int) -> str:
    """Describe the size of a comparable sample without implying statistical certainty."""
    if count <= 0:
        return "insufficient"
    if count < 10:
        return "low"
    if count < 30:
        return "moderate"
    return "high"


def _latest_scraped_at(props: list[Property]) -> datetime | None:
    """Return the latest source timestamp, treating naive legacy timestamps as UTC."""
    timestamps = [prop.scraped_at for prop in props if prop.scraped_at is not None]
    if not timestamps:
        return None
    normalized = [
        value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        for value in timestamps
    ]
    return max(normalized)


def get_market_stats(transaction_type: str = "sale") -> MarketStatsOut:
    """Aggregate full-corpus statistics for one transaction type."""
    if transaction_type not in {"sale", "rent"}:
        raise ValueError("transaction_type must be 'sale' or 'rent'")
    price_period = "monthly" if transaction_type == "rent" else "one_time"
    props = [
        p
        for p in _load_all_indexed_properties()
        if p.transaction_type == transaction_type and p.price_period == price_period
    ]
    if not props:
        return MarketStatsOut(transaction_type=transaction_type, price_period=price_period)

    prices = [p.price for p in props if p.price is not None and p.price > 0]
    ppsqm = [p.price_per_sqm for p in props if p.price_per_sqm is not None and p.price_per_sqm > 0]

    sources_counter = Counter(p.source or "Unknown" for p in props)
    types_counter = Counter(p.property_type or "Unknown" for p in props)

    loc_groups: dict[str, list[Property]] = defaultdict(list)
    loc_labels: dict[str, Counter[str]] = defaultdict(Counter)
    for prop in props:
        if not prop.location:
            continue
        loc_norm = normalize_text(prop.location)
        if not loc_norm:
            continue
        loc_groups[loc_norm].append(prop)
        loc_labels[loc_norm][prop.location.strip()] += 1

    top_locations: list[LocationStatsSummary] = []
    for loc_norm, group_props in loc_groups.items():
        display_loc = loc_labels[loc_norm].most_common(1)[0][0]
        g_prices = [p.price for p in group_props if p.price is not None and p.price > 0]
        g_ppsqm = [
            p.price_per_sqm for p in group_props if p.price_per_sqm is not None and p.price_per_sqm > 0
        ]
        top_locations.append(
            LocationStatsSummary(
                location=display_loc,
                count=len(group_props),
                avg_price=_mean_or_none(g_prices),
                median_price=_median_or_none(g_prices),
                avg_price_per_sqm=_mean_or_none(g_ppsqm),
                median_price_per_sqm=_median_or_none(g_ppsqm),
            )
        )

    top_locations.sort(key=lambda item: item.count, reverse=True)

    return MarketStatsOut(
        total_properties=len(props),
        transaction_type=transaction_type,
        price_period=price_period,
        latest_data_at=_latest_scraped_at(props),
        avg_price=_mean_or_none(prices),
        median_price=_median_or_none(prices),
        avg_price_per_sqm=_mean_or_none(ppsqm),
        median_price_per_sqm=_median_or_none(ppsqm),
        sources=dict(sources_counter.most_common()),
        property_types=dict(types_counter.most_common()),
        top_locations=top_locations[:10],
    )


def _filter_location_properties(
    props: list[Property],
    location: str,
    property_type: str | None = None,
    transaction_type: str = "sale",
) -> list[Property]:
    aliases = {normalize_text(a) for a in expand_location_aliases(location)}
    aliases.discard("")
    loc_input_norm = normalize_text(location)
    if loc_input_norm:
        aliases.add(loc_input_norm)
    if not aliases:
        return []

    pt_norm = normalize_text(property_type) if property_type else ""
    matched: list[Property] = []

    for prop in props:
        expected_period = "monthly" if transaction_type == "rent" else "one_time"
        if prop.transaction_type != transaction_type or prop.price_period != expected_period:
            continue
        prop_loc_norm = normalize_text(prop.location)
        if not prop_loc_norm:
            continue
        if not any(alias in prop_loc_norm for alias in aliases):
            continue
        if pt_norm:
            prop_type_norm = normalize_text(prop.property_type)
            if not prop_type_norm or (pt_norm not in prop_type_norm and prop_type_norm not in pt_norm):
                continue
        matched.append(prop)

    return matched


def get_location_price_stats(
    location: str,
    property_type: str | None = None,
    transaction_type: str = "sale",
) -> LocationPriceStatsOut:
    """Compute detailed price and price-per-sqm distribution for a district and its aliases."""
    props = _load_all_indexed_properties()
    if transaction_type not in {"sale", "rent"}:
        raise ValueError("transaction_type must be 'sale' or 'rent'")
    price_period = "monthly" if transaction_type == "rent" else "one_time"
    matched = _filter_location_properties(
        props,
        location=location,
        property_type=property_type,
        transaction_type=transaction_type,
    )
    if not matched:
        return LocationPriceStatsOut(
            location=location,
            property_type=property_type,
            transaction_type=transaction_type,
            price_period=price_period,
            count=0,
        )

    prices = sorted(p.price for p in matched if p.price is not None and p.price > 0)
    ppsqm = sorted(p.price_per_sqm for p in matched if p.price_per_sqm is not None and p.price_per_sqm > 0)

    return LocationPriceStatsOut(
        location=location,
        property_type=property_type,
        transaction_type=transaction_type,
        price_period=price_period,
        latest_data_at=_latest_scraped_at(matched),
        sample_confidence=_sample_confidence(len(matched)),
        count=len(matched),
        min_price=round(prices[0], 2) if prices else None,
        max_price=round(prices[-1], 2) if prices else None,
        avg_price=_mean_or_none(prices),
        median_price=_median_or_none(prices),
        min_price_per_sqm=round(ppsqm[0], 2) if ppsqm else None,
        max_price_per_sqm=round(ppsqm[-1], 2) if ppsqm else None,
        avg_price_per_sqm=_mean_or_none(ppsqm),
        median_price_per_sqm=_median_or_none(ppsqm),
        p25_price_per_sqm=_percentile(ppsqm, 0.25),
        p75_price_per_sqm=_percentile(ppsqm, 0.75),
    )


def evaluate_property(req: EvaluatePropertyRequest) -> EvaluatePropertyOut:
    """Evaluate an asking price against real comparable listings in the target location."""
    asking_ppsqm = round(req.asking_price / req.area_sqm, 2)
    stats = get_location_price_stats(
        req.location,
        req.property_type,
        transaction_type=req.transaction_type,
    )

    comparable_count = stats.count
    market_median = stats.median_price_per_sqm
    market_avg = stats.avg_price_per_sqm
    benchmark = market_median if market_median is not None else market_avg

    if comparable_count == 0 or benchmark is None or benchmark <= 0:
        return EvaluatePropertyOut(
            location=req.location,
            transaction_type=req.transaction_type,
            price_period="monthly" if req.transaction_type == "rent" else "one_time",
            latest_data_at=stats.latest_data_at,
            sample_confidence=stats.sample_confidence,
            area_sqm=req.area_sqm,
            asking_price=req.asking_price,
            asking_price_per_sqm=asking_ppsqm,
            comparable_count=comparable_count,
            market_median_price_per_sqm=market_median,
            market_avg_price_per_sqm=market_avg,
            estimated_fair_price=None,
            deviation_percent=None,
            verdict="insufficient_data",
            comparables=[],
        )

    estimated_fair_price = round(benchmark * req.area_sqm, 2)
    deviation_percent = round(((asking_ppsqm - benchmark) / benchmark) * 100.0, 2)

    if deviation_percent <= -10.0:
        verdict = "below_market"
    elif deviation_percent >= 10.0:
        verdict = "above_market"
    else:
        verdict = "fair"

    candidates = _filter_location_properties(
        _load_all_indexed_properties(),
        location=req.location,
        property_type=req.property_type,
        transaction_type=req.transaction_type,
    )

    def _comp_rank(prop: Property) -> tuple[int, float, float]:
        if req.bedrooms is not None:
            bed_diff = abs(prop.bedrooms - req.bedrooms) if prop.bedrooms is not None else 100
        else:
            bed_diff = 0
        area_diff = abs((prop.area_sqm or req.area_sqm) - req.area_sqm)
        price_diff = abs((prop.price or req.asking_price) - req.asking_price)
        return (bed_diff, area_diff, price_diff)

    candidates.sort(key=_comp_rank)

    return EvaluatePropertyOut(
        location=req.location,
        transaction_type=req.transaction_type,
        price_period="monthly" if req.transaction_type == "rent" else "one_time",
        latest_data_at=stats.latest_data_at,
        sample_confidence=stats.sample_confidence,
        area_sqm=req.area_sqm,
        asking_price=req.asking_price,
        asking_price_per_sqm=asking_ppsqm,
        comparable_count=comparable_count,
        market_median_price_per_sqm=market_median,
        market_avg_price_per_sqm=market_avg,
        estimated_fair_price=estimated_fair_price,
        deviation_percent=deviation_percent,
        verdict=verdict,
        comparables=candidates[:4],
    )
