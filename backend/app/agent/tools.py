from __future__ import annotations

import json
import logging
import math
from typing import Any

from langchain_core.tools import tool

from app.agent.guardrails import sanitize_untrusted_text
from app.db.session import SessionLocal
from app.rag.retrieval import (
    doc_to_property,
    get_location_price_stats,
    get_property,
    retrieve_properties,
)
from app.schemas.contract import LocationPriceStatsOut, Property
from app.services.interest import InterestError, create_interest

logger = logging.getLogger("aqar_ai.agent.tools")


def _json_dumps(payload: Any) -> str:
    """Serialize tool output cleanly with UTF-8 Arabic preservation."""
    return json.dumps(payload, ensure_ascii=False)


def _sanitize_property(prop: Property) -> Property:
    """Sanitize untrusted text fields on a canonical Property model."""
    clean_title = sanitize_untrusted_text(prop.title, max_len=300) or "Property Listing"
    clean_description = (
        sanitize_untrusted_text(prop.description, max_len=1000) or None if prop.description else None
    )
    clean_chunk = sanitize_untrusted_text(prop.chunk_text, max_len=1000) or None if prop.chunk_text else None
    return prop.model_copy(
        update={
            "title": clean_title,
            "description": clean_description,
            "chunk_text": clean_chunk,
        }
    )


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


@tool
def search_properties(
    query: str,
    min_price: float | None = None,
    max_price: float | None = None,
    min_bedrooms: int | None = None,
    min_area: float | None = None,
    location_keyword: str | None = None,
    property_type: str | None = None,
    sources: list[str] | None = None,
    transaction_type: str | None = None,
) -> str:
    """Search indexed Egyptian real-estate listings matching query and optional filters.

    Args:
        query: Natural-language search query in Arabic or English.
        min_price: Optional minimum listing price in EGP (or EGP/month for rentals).
        max_price: Optional maximum listing price in EGP (or EGP/month for rentals).
        min_bedrooms: Optional minimum number of bedrooms.
        min_area: Optional minimum unit area in square meters (m²).
        location_keyword: Optional Egyptian district, compound, or city name.
        property_type: Optional unit type (e.g., Apartment, Villa, Townhouse, Duplex, Chalet).
        sources: Optional list of listing sources (e.g., Property Finder, Nawy, Aqarmap).
        transaction_type: Optional sale or rent listing filter.
    """
    cleaned_loc = (
        location_keyword.strip() if isinstance(location_keyword, str) and location_keyword.strip() else None
    )
    cleaned_type = property_type.strip() if isinstance(property_type, str) and property_type.strip() else None
    cleaned_sources = (
        [str(src).strip() for src in sources if src and str(src).strip()] or None if sources else None
    )
    effective_query = (query or "").strip() or cleaned_loc or cleaned_type or "real estate Egypt"

    if min_price is not None and min_price < 0:
        return _json_dumps(
            {"count": 0, "query": effective_query, "results": [], "error": "min_price must be >= 0"}
        )
    if max_price is not None and max_price < 0:
        return _json_dumps(
            {"count": 0, "query": effective_query, "results": [], "error": "max_price must be >= 0"}
        )
    if min_price is not None and max_price is not None and min_price > max_price:
        return _json_dumps(
            {
                "count": 0,
                "query": effective_query,
                "results": [],
                "error": "min_price cannot exceed max_price",
            }
        )
    if min_bedrooms is not None and min_bedrooms < 0:
        return _json_dumps(
            {"count": 0, "query": effective_query, "results": [], "error": "min_bedrooms must be >= 0"}
        )
    if min_area is not None and min_area < 0:
        return _json_dumps(
            {"count": 0, "query": effective_query, "results": [], "error": "min_area must be >= 0"}
        )

    try:
        docs = retrieve_properties(
            query=effective_query,
            k=6,
            min_price=min_price,
            max_price=max_price,
            min_bedrooms=min_bedrooms,
            min_area=min_area,
            location_keyword=cleaned_loc,
            property_type=cleaned_type,
            sources=cleaned_sources,
            transaction_type=transaction_type if transaction_type in {"sale", "rent"} else None,
        )
    except Exception as exc:
        logger.warning("search_properties retrieval failed: %s", exc)
        return _json_dumps(
            {
                "count": 0,
                "query": effective_query,
                "results": [],
                "error": f"Property retrieval unavailable: {exc}",
            }
        )

    results: list[dict[str, Any]] = []
    for item in docs or []:
        prop = item if isinstance(item, Property) else doc_to_property(item)
        sanitized = _sanitize_property(prop)
        results.append(sanitized.model_dump(mode="json"))

    note = (
        "No matching properties found in indexed listings."
        if not results
        else "Results retrieved from indexed listings."
    )
    return _json_dumps(
        {
            "count": len(results),
            "query": effective_query,
            "results": results,
            "note": note,
        }
    )


@tool
def compare_properties(property_ids: list[str]) -> str:
    """Compare up to 6 real-estate listings side by side using real indexed property IDs.

    Args:
        property_ids: List of 1 to 6 canonical `property_id` values to compare.
    """
    cleaned_ids: list[str] = []
    seen: set[str] = set()
    for raw_id in property_ids or []:
        pid = str(raw_id or "").strip()
        if not pid or pid in seen:
            continue
        seen.add(pid)
        cleaned_ids.append(pid)
        if len(cleaned_ids) >= 6:
            break

    if not cleaned_ids:
        return _json_dumps(
            {
                "count": 0,
                "results": [],
                "missing_ids": [],
                "highlights": {
                    "lowest_price_id": None,
                    "best_value_per_sqm_id": None,
                },
                "error": "At least one property_id is required.",
            }
        )

    results: list[dict[str, Any]] = []
    missing_ids: list[str] = []

    for pid in cleaned_ids:
        try:
            prop = get_property(pid)
        except Exception as exc:
            logger.warning("compare_properties lookup failed for %s: %s", pid, exc)
            prop = None

        if prop is None:
            missing_ids.append(pid)
            continue

        sanitized = _sanitize_property(prop)
        row = sanitized.model_dump(mode="json")

        price = sanitized.price
        area = sanitized.area_sqm
        price_per_sqm = sanitized.price_per_sqm
        if price_per_sqm is None and price is not None and price > 0 and area is not None and area > 0:
            price_per_sqm = round(price / area, 2)

        down_payment_10pct: float | None = None
        monthly_8yr_0pct: float | None = None
        if price is not None and price > 0:
            down_payment_10pct = round(price * 0.10, 2)
            monthly_8yr_0pct = round((price * 0.90) / 96.0, 2)

        row.update(
            {
                "price": price,
                "area_sqm": area,
                "price_per_sqm": price_per_sqm,
                "down_payment_10pct": down_payment_10pct,
                "monthly_8yr_0pct": monthly_8yr_0pct,
                "bedrooms": sanitized.bedrooms,
                "bathrooms": sanitized.bathrooms,
                "location": sanitized.location,
                "source": sanitized.source,
                "url": sanitized.url,
            }
        )
        results.append(row)

    priced = [r for r in results if isinstance(r.get("price"), (int, float)) and r["price"] > 0]
    lowest_price_id = min(priced, key=lambda item: float(item["price"]))["property_id"] if priced else None

    valued = [
        r for r in results if isinstance(r.get("price_per_sqm"), (int, float)) and r["price_per_sqm"] > 0
    ]
    best_value_per_sqm_id = (
        min(valued, key=lambda item: float(item["price_per_sqm"]))["property_id"] if valued else None
    )

    highlights = {
        "lowest_price_id": lowest_price_id,
        "best_value_per_sqm_id": best_value_per_sqm_id,
    }
    return _json_dumps(
        {
            "count": len(results),
            "results": results,
            "missing_ids": missing_ids,
            "highlights": highlights,
        }
    )


@tool
def get_price_stats(
    location: str,
    property_type: str | None = None,
    transaction_type: str = "sale",
) -> str:
    """Compute real market price and price-per-m² statistics for an Egyptian district or compound.

    Args:
        location: Egyptian district, compound, or governorate (Arabic or English).
        property_type: Optional property type filter (e.g., Apartment, Villa).
        transaction_type: Sale or rent (defaults to sale); rent statistics are monthly.
    """
    cleaned_location = (location or "").strip()
    cleaned_type = property_type.strip() if isinstance(property_type, str) and property_type.strip() else None
    if not cleaned_location:
        return LocationPriceStatsOut(
            location="",
            property_type=cleaned_type,
            transaction_type=transaction_type if transaction_type in {"sale", "rent"} else "sale",
            count=0,
        ).model_dump_json()

    try:
        stats = get_location_price_stats(
            cleaned_location,
            property_type=cleaned_type,
            transaction_type=transaction_type if transaction_type in {"sale", "rent"} else "sale",
        )
        return stats.model_dump_json()
    except Exception as exc:
        logger.warning("get_price_stats failed for location=%s: %s", cleaned_location, exc)
        return _json_dumps(
            {
                "location": cleaned_location,
                "property_type": cleaned_type,
                "count": 0,
                "error": f"Failed to compute price stats: {exc}",
            }
        )


@tool
def register_interest(
    property_id: str,
    buyer_name: str,
    buyer_phone: str,
    notes: str | None = None,
) -> str:
    """Record a non-binding buyer interest inquiry for an indexed property (NOT a final booking).

    Args:
        property_id: Canonical property_id of the real listing.
        buyer_name: Buyer full name (at least 3 characters).
        buyer_phone: Egyptian mobile number in 01XXXXXXXXX or +201XXXXXXXXX format.
        notes: Optional buyer notes or preferred viewing time.
    """
    db = None
    try:
        db = SessionLocal()
        row = create_interest(
            db,
            property_id=property_id,
            buyer_name=buyer_name,
            buyer_phone=buyer_phone,
            notes=notes,
        )
        return _json_dumps(
            {
                "status": "registered",
                "interest_id": str(row.id),
                "property_id": row.property_id,
                "property_title": row.property_title,
                "price_egp": row.price_egp,
                "note": "Interest inquiry recorded. This is NOT a final booking.",
            }
        )
    except InterestError as exc:
        return _json_dumps({"status": "error", "detail": str(exc)})
    except Exception as exc:
        logger.exception("register_interest database error for property_id=%s", property_id)
        return _json_dumps({"status": "error", "detail": str(exc)})
    finally:
        if db is not None:
            db.close()


@tool
def calculate_installment(
    total_price: float,
    down_payment_percent: float = 10.0,
    years: int = 8,
    annual_interest_rate: float = 0.0,
    transaction_type: str = "sale",
) -> str:
    """Calculate an indicative property installment schedule (down payment, monthly, quarterly).

    Args:
        total_price: Total unit price in EGP (must be > 0).
        down_payment_percent: Down payment percentage (0 <= value < 100).
        years: Installment tenure in years (1 <= years <= 40).
        annual_interest_rate: Annual interest rate percentage (0 <= rate <= 100).
        transaction_type: Must be sale; rental amounts are recurring payments, not purchase prices.
    """
    if transaction_type != "sale":
        msg = "Installment estimates apply to sale prices only; rental prices are monthly recurring amounts."
        return _json_dumps({"status": "error", "error": msg, "detail": msg})

    if not _is_finite_number(total_price) or total_price <= 0:
        msg = "total_price must be greater than 0."
        return _json_dumps({"status": "error", "error": msg, "detail": msg})

    if not _is_finite_number(down_payment_percent) or down_payment_percent < 0 or down_payment_percent >= 100:
        msg = "down_payment_percent must satisfy 0 <= down_payment_percent < 100."
        return _json_dumps({"status": "error", "error": msg, "detail": msg})

    if not _is_finite_number(years) or int(years) != float(years) or years < 1 or years > 40:
        msg = "years must be an integer between 1 and 40."
        return _json_dumps({"status": "error", "error": msg, "detail": msg})

    if not _is_finite_number(annual_interest_rate) or annual_interest_rate < 0 or annual_interest_rate > 100:
        msg = "annual_interest_rate must satisfy 0 <= annual_interest_rate <= 100."
        return _json_dumps({"status": "error", "error": msg, "detail": msg})

    price_f = float(total_price)
    dp_pct_f = float(down_payment_percent)
    years_i = int(years)
    rate_f = float(annual_interest_rate)

    down_payment = round(price_f * (dp_pct_f / 100.0), 2)
    financed_principal = round(price_f - down_payment, 2)
    total_months = years_i * 12
    total_quarters = years_i * 4

    if rate_f == 0.0:
        monthly = round(financed_principal / total_months, 2)
        quarterly = round(financed_principal / total_quarters, 2)
        total_payable = round(price_f, 2)
    else:
        monthly_rate = (rate_f / 100.0) / 12.0
        quarterly_rate = (rate_f / 100.0) / 4.0

        m_factor = (1.0 + monthly_rate) ** total_months
        monthly_raw = financed_principal * (monthly_rate * m_factor) / (m_factor - 1.0)

        q_factor = (1.0 + quarterly_rate) ** total_quarters
        quarterly_raw = financed_principal * (quarterly_rate * q_factor) / (q_factor - 1.0)

        monthly = round(monthly_raw, 2)
        quarterly = round(quarterly_raw, 2)
        total_payable = round(down_payment + (monthly_raw * total_months), 2)

    return _json_dumps(
        {
            "total_price": round(price_f, 2),
            "down_payment_percent": round(dp_pct_f, 2),
            "down_payment": down_payment,
            "financed_principal": financed_principal,
            "years": years_i,
            "months": total_months,
            "annual_interest_rate": round(rate_f, 4),
            "monthly": monthly,
            "quarterly": quarterly,
            "total_payable": total_payable,
            "note": "estimate only",
        }
    )


TOOLS = [
    search_properties,
    compare_properties,
    get_price_stats,
    register_interest,
    calculate_installment,
]
