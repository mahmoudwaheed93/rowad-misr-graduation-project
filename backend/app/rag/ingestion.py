from __future__ import annotations

import ast
import json
import logging
import math
import re
from pathlib import Path
from typing import Any

import pandas as pd

from app.core.config import settings
from app.rag.normalize import normalize_text

logger = logging.getLogger("aqar_ai.ingest")

_BACKEND_DIR = Path(__file__).resolve().parents[2]
_NULL_STRINGS = frozenset({"", "nan", "none", "null", "n/a", "na", "nil", "-"})
_NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")
_MULT_AFTER_RE = re.compile(r"^\s*(مليون|ملايين|million|m(?![a-z0-9²³])|الف|الاف|k(?![a-z0-9]))")
_DIGIT_TRANS = str.maketrans(
    {
        "٠": "0",
        "١": "1",
        "٢": "2",
        "٣": "3",
        "٤": "4",
        "٥": "5",
        "٦": "6",
        "٧": "7",
        "٨": "8",
        "٩": "9",
        "۰": "0",
        "۱": "1",
        "۲": "2",
        "۳": "3",
        "۴": "4",
        "۵": "5",
        "۶": "6",
        "۷": "7",
        "۸": "8",
        "۹": "9",
        "٫": ".",
        "٬": ",",
    }
)


def resolve_data_path(path: str | Path) -> Path:
    """Resolve relative settings paths cleanly whether invoked from backend/ or repo root."""
    candidate = Path(path)
    if candidate.is_absolute() or candidate.exists():
        return candidate
    if str(path).replace("\\", "/").startswith("../"):
        backend_rel = (_BACKEND_DIR / candidate).resolve()
        if backend_rel.exists() or backend_rel.parent.exists():
            return backend_rel
    return candidate


def _is_null(val: Any) -> bool:
    """Return True if value represents null, NaN, empty container, or sentinel string."""
    if val is None:
        return True
    if isinstance(val, (list, tuple, set, dict)):
        return len(val) == 0
    if isinstance(val, str):
        return val.strip().lower() in _NULL_STRINGS
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return True
    try:
        res = pd.isna(val)
        return bool(res) if isinstance(res, (bool,)) or getattr(res, "ndim", 0) == 0 else False
    except (TypeError, ValueError):
        return False


def _first(row: Any, *keys: str, default: Any = None) -> Any:
    """Return the first non-null field value across candidate column/key names."""
    if row is None:
        return default

    for key in keys:
        try:
            val = row.get(key) if hasattr(row, "get") else row[key]
        except (KeyError, IndexError, TypeError):
            val = None
        if not _is_null(val):
            return val

    # Case-insensitive fallback when row keys aren't already lowercased
    lower_map: dict[str, Any] = {}
    if hasattr(row, "items"):
        lower_map = {str(k).strip().lower(): v for k, v in row.items()}
    for key in keys:
        val = lower_map.get(key.lower())
        if not _is_null(val):
            return val

    return default


def _clean_text(val: Any, default: str = "") -> str:
    """Normalize whitespace and return a clean string, or default when null."""
    if _is_null(val):
        return default
    cleaned = re.sub(r"\s+", " ", str(val)).strip()
    return cleaned if cleaned.lower() not in _NULL_STRINGS else default


def _clean_number(val: Any, as_int: bool = False) -> int | float | None:
    """Parse a numeric field from raw int/float/string, handling Arabic digits and units."""
    if _is_null(val) or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        if math.isnan(val) or math.isinf(val):
            return None
        return int(round(val)) if as_int else float(val)

    text = str(val).translate(_DIGIT_TRANS).strip().lower()
    if text in _NULL_STRINGS:
        return None
    if as_int and ("studio" in text or "استوديو" in text or "استديو" in text):
        return 0

    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = re.sub(r"(?<=\d),(?=\d)", ".", text)

    match = _NUMBER_RE.search(text)
    if not match:
        return None
    try:
        num = float(match.group(0))
    except ValueError:
        return None

    trailing = normalize_text(text[match.end() :])
    mult_match = _MULT_AFTER_RE.match(trailing)
    if mult_match:
        unit = mult_match.group(1)
        if unit in {"مليون", "ملايين", "million", "m"}:
            num *= 1_000_000.0
        elif unit in {"الف", "الاف", "k"}:
            num *= 1_000.0

    return int(round(num)) if as_int else float(num)


def _parse_amenities(raw: Any) -> list[str]:
    """Parse amenities from list, JSON/Python list string, or delimited string."""
    if _is_null(raw):
        return []
    if isinstance(raw, (list, tuple, set)):
        items = [str(item).strip() for item in raw]
    elif isinstance(raw, str):
        text = raw.strip()
        parsed_list: list[Any] | None = None
        if text.startswith("[") and text.endswith("]"):
            for parser in (json.loads, ast.literal_eval):
                try:
                    candidate = parser(text)
                    if isinstance(candidate, (list, tuple, set)):
                        parsed_list = list(candidate)
                        break
                except (ValueError, SyntaxError, TypeError):
                    continue
        if parsed_list is not None:
            items = [str(item).strip() for item in parsed_list]
        else:
            items = [part.strip(" '\"\t\r\n") for part in re.split(r"[,;|•\n]+", text)]
    else:
        return []

    seen: set[str] = set()
    cleaned: list[str] = []
    for item in items:
        if not item or item.lower() in _NULL_STRINGS:
            continue
        key = item.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(item)
    return cleaned


def detect_source(row: Any) -> str:
    """Detect listing portal source from URL or source columns, defaulting to settings.DEFAULT_SOURCE."""
    url = _clean_text(_first(row, "detail_url", "url", "link", "listing_url")).lower()
    source_val = _clean_text(_first(row, "source", "portal", "platform")).lower()
    combined = f"{url} {source_val}"

    if "propertyfinder" in combined or "property finder" in combined:
        return "Property Finder"
    if "nawy" in combined:
        return "Nawy"
    if "aqarmap" in combined:
        return "Aqarmap"
    return settings.DEFAULT_SOURCE


def _extract_location(row: Any) -> str | None:
    """Extract the most descriptive location string from available location columns."""
    direct = _clean_text(_first(row, "location_full", "location", "address", "full_location"))
    if direct:
        return direct
    parts = [
        _clean_text(_first(row, key))
        for key in ("compound", "district", "subregion", "region", "city", "governorate")
    ]
    non_empty = [p for p in parts if p]
    if not non_empty:
        return None
    deduped = list(dict.fromkeys(non_empty))
    return ", ".join(deduped)


def normalize_row(row: Any, idx: int, source_file: str | None = None) -> dict[str, Any]:
    """Normalize a raw CSV/dict listing record into canonical Property-compatible metadata."""
    source = detect_source(row)
    raw_id = _clean_text(_first(row, "property_id", "listing_id", "id", "ref_id", "reference"))
    prefix = re.sub(r"[^a-z0-9]", "", source.lower())[:2] or "pr"
    property_id = raw_id or f"gen_{prefix}_{idx}"

    title = _clean_text(_first(row, "title", "name", "headline"), default="Property Listing")
    # `category` in the source dataset is the transaction category (buy/rent), not unit type.
    property_type = _clean_text(_first(row, "property_type", "type", "unit_type")) or None
    location = _extract_location(row)

    transaction_tokens = normalize_text(
        " ".join(
            _clean_text(_first(row, key))
            for key in ("category", "offering_type", "transaction_type", "deal_type")
            if _clean_text(_first(row, key))
        )
    )
    if re.search(r"\b(rent|rental|lease|monthly)\b|إيجار|ايجار|للايجار", transaction_tokens):
        transaction_type = "rent"
    elif re.search(r"\b(buy|sale|sell)\b|للبيع|بيع", transaction_tokens):
        transaction_type = "sale"
    else:
        transaction_type = "unknown"

    raw_price_period = normalize_text(_clean_text(_first(row, "price_period", "payment_period")))
    if raw_price_period in {"monthly", "month", "per month", "monthly rent"}:
        price_period = "monthly"
    elif raw_price_period in {"sell", "sale", "total", "one time", "one-time"} or (
        not raw_price_period and transaction_type == "sale"
    ):
        price_period = "one_time"
    else:
        price_period = "unknown"

    price = _clean_number(_first(row, "price", "price_egp", "amount", "total_price"))
    area_sqm = _clean_number(_first(row, "area_sqm", "area_value", "area", "size", "sqm", "built_up_area"))
    bedrooms = _clean_number(_first(row, "bedrooms", "beds", "rooms", "num_bedrooms"), as_int=True)
    bathrooms = _clean_number(_first(row, "bathrooms", "baths", "num_bathrooms"), as_int=True)
    payment_method = _clean_text(_first(row, "payment_method", "payment", "payment_plan")) or None
    amenities = _parse_amenities(_first(row, "amenities", "features", "facilities"))
    description = _clean_text(_first(row, "description", "details", "summary")) or None

    raw_url = _clean_text(_first(row, "detail_url", "url", "link", "listing_url"))
    is_website = raw_url.startswith(("http://", "https://"))
    url = raw_url if is_website else None
    source_type = "website" if is_website else "csv"
    resolved_source_file = (source_file or settings.RAW_CSV_PATH) if source_type == "csv" else None

    price_per_sqm: float | None = None
    if price is not None and area_sqm is not None and price > 0 and area_sqm > 0:
        price_per_sqm = round(price / area_sqm, 2)

    return {
        "property_id": property_id,
        "title": title,
        "transaction_type": transaction_type,
        "price_period": price_period,
        "property_type": property_type,
        "location": location,
        "price": price,
        "area_sqm": area_sqm,
        "bedrooms": bedrooms,
        "bathrooms": bathrooms,
        "payment_method": payment_method,
        "amenities": amenities,
        "description": description,
        "url": url,
        "source": source,
        "source_type": source_type,
        "source_file": resolved_source_file,
        "price_per_sqm": price_per_sqm,
        "scraped_at": _clean_text(_first(row, "scraped_at")) or None,
    }


def to_text(m: dict[str, Any]) -> str:
    """Build a rich text representation of a normalized property record for indexing."""
    amenities = m.get("amenities") or []
    amenities_str = ", ".join(amenities) if isinstance(amenities, list) else str(amenities)

    lines = [
        f"Title: {m.get('title') or 'Property Listing'}",
        f"Transaction: {m.get('transaction_type')}" if m.get("transaction_type") != "unknown" else "",
        f"Source: {m.get('source')}" if m.get("source") else "",
        f"Type: {m.get('property_type')}" if m.get("property_type") else "",
        f"Location: {m.get('location')}" if m.get("location") else "",
        (
            f"Price: {m['price']:,.0f} EGP/month"
            if m.get("price") is not None and m.get("price_period") == "monthly"
            else f"Price: {m['price']:,.0f} EGP"
            if m.get("price") is not None and m.get("price_period") == "one_time"
            else ""
        ),
        (
            f"Price per sqm: {m['price_per_sqm']:,.0f} EGP/sqm/month"
            if m.get("price_per_sqm") is not None and m.get("price_period") == "monthly"
            else f"Price per sqm: {m['price_per_sqm']:,.0f} EGP/sqm"
            if m.get("price_per_sqm") is not None and m.get("price_period") == "one_time"
            else ""
        ),
        f"Area: {m['area_sqm']:g} sqm" if m.get("area_sqm") is not None else "",
        f"Bedrooms: {m['bedrooms']}" if m.get("bedrooms") is not None else "",
        f"Bathrooms: {m['bathrooms']}" if m.get("bathrooms") is not None else "",
        f"Payment Method: {m.get('payment_method')}" if m.get("payment_method") else "",
        f"Amenities: {amenities_str}" if amenities_str else "",
        f"Description: {m.get('description')}" if m.get("description") else "",
    ]
    return "\n".join(line for line in lines if line)


def ingest_all_sources(
    csv_path: str | None = None,
    output_path: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Read raw CSV listings, validate/deduplicate records, and write normalized JSON."""
    src_path = resolve_data_path(csv_path or settings.RAW_CSV_PATH)
    dst_path = resolve_data_path(output_path or settings.PROCESSED_JSON_PATH)

    if not src_path.exists():
        raise FileNotFoundError(f"Raw CSV dataset not found at {src_path}")

    df = pd.read_csv(src_path, low_memory=False)
    df.columns = [str(col).strip().lower() for col in df.columns]

    records: list[dict[str, Any]] = []
    seen_keys: set[Any] = set()
    rejected = {
        "no_price": 0,
        "low_price": 0,
        "no_location": 0,
        "duplicate": 0,
    }

    if limit is None or limit > 0:
        for idx, row in df.iterrows():
            norm = normalize_row(row, int(idx), source_file=str(src_path))

            if norm["price"] is None:
                rejected["no_price"] += 1
                continue
            if norm["price"] < settings.MIN_PRICE_EGP:
                rejected["low_price"] += 1
                continue

            loc_norm = normalize_text(norm["location"])
            if not loc_norm or loc_norm == "unknown":
                rejected["no_location"] += 1
                continue

            if norm["url"]:
                dedup_key: Any = ("url", norm["url"].strip().lower())
            else:
                dedup_key = (
                    "tuple",
                    normalize_text(norm["title"]),
                    norm["price"],
                    loc_norm,
                )

            if dedup_key in seen_keys:
                rejected["duplicate"] += 1
                continue
            seen_keys.add(dedup_key)

            records.append(
                {
                    "id": norm["property_id"],
                    "page_content": to_text(norm),
                    "metadata": norm,
                }
            )
            if limit is not None and len(records) >= limit:
                break

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with open(dst_path, "w", encoding="utf-8") as fh:
        json.dump(records, fh, ensure_ascii=False, indent=2)

    logger.info(
        "Ingested %d valid listings from %s -> %s (rejected: no_price=%d, low_price=%d, no_location=%d, duplicate=%d)",
        len(records),
        src_path,
        dst_path,
        rejected["no_price"],
        rejected["low_price"],
        rejected["no_location"],
        rejected["duplicate"],
        extra={
            "ingested": len(records),
            "rejected": rejected,
            "csv_path": str(src_path),
            "output_path": str(dst_path),
        },
    )
    return records


ingest_csv_to_json = ingest_all_sources
