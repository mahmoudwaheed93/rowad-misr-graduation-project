import contextvars
import json
import re
import threading
import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus
import httpx
from bs4 import BeautifulSoup
from langchain_core.tools import tool
from app.rag.retrieval import retrieve_properties

_CURRENT_SESSION_CTX: contextvars.ContextVar[str] = contextvars.ContextVar(
    "current_session_ctx", default="default_session"
)
_SESSION_META_LOCK = threading.Lock()
_SESSION_META_STORE: dict[str, list[dict]] = {}
ORDERS_FILE = Path("data/orders/purchase_orders.json")
PROCESSED_JSON_PATH = Path("data/processed/property_documents.json")
RAW_PF_CSV_PATH = Path(r"D:\users\propertyfinder.csv")

_LIVE_PORTAL_CACHE: dict[tuple, tuple[float, list[dict]]] = {}
_CACHE_TTL_SECONDS = 300

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}


def reset_retrieved_meta(session_id: Optional[str] = None) -> None:
    """Bind current context to `session_id` and clear its retrieved property metadata."""
    sid = session_id or _CURRENT_SESSION_CTX.get()
    _CURRENT_SESSION_CTX.set(sid)
    with _SESSION_META_LOCK:
        _SESSION_META_STORE[sid] = []


def get_last_retrieved_meta(session_id: Optional[str] = None) -> list[dict]:
    """Return retrieved property metadata for the given or current session."""
    sid = session_id or _CURRENT_SESSION_CTX.get()
    with _SESSION_META_LOCK:
        return list(_SESSION_META_STORE.get(sid, []))


def get_purchase_orders() -> list[dict]:
    """Load saved property purchase/reservation orders."""
    if not ORDERS_FILE.exists():
        return []
    try:
        data = json.loads(ORDERS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _is_direct_listing_url(url: Optional[str]) -> bool:
    if not url or not isinstance(url, str):
        return False
    u = url.strip().lower()
    if not (u.startswith("http://") or u.startswith("https://")):
        return False
    return "/search?" not in u and "?q=" not in u


@lru_cache(maxsize=1)
def _get_pf_detail_url_map() -> dict[str, str]:
    """Build a fast lookup from listing_id -> exact Property Finder detail_url from CSV."""
    if not RAW_PF_CSV_PATH.exists():
        return {}
    try:
        import pandas as pd

        df = pd.read_csv(RAW_PF_CSV_PATH, usecols=["listing_id", "detail_url"], low_memory=False)
        df = df.dropna(subset=["listing_id", "detail_url"])
        return dict(zip(df["listing_id"].astype(str).str.strip(), df["detail_url"].astype(str).str.strip()))
    except Exception:
        return {}


def _lookup_csv_chunk(property_id: str) -> Optional[dict]:
    """Find a property's original file chunk in processed JSON by property_id."""
    if not property_id or not PROCESSED_JSON_PATH.exists():
        return None
    try:
        items = json.loads(PROCESSED_JSON_PATH.read_text(encoding="utf-8"))
        for item in items:
            meta = item.get("metadata", {})
            if str(meta.get("property_id") or item.get("id")) == str(property_id):
                return {
                    "source_type": "csv",
                    "source_file": meta.get("source_file") or str(PROCESSED_JSON_PATH),
                    "chunk_id": meta.get("chunk_id") or f"{property_id}::chunk_0",
                    "chunk_text": item.get("page_content", ""),
                }
    except Exception:
        pass
    return None


def _scrape_nawy_listings(
    query: str,
    bedrooms: Optional[int] = None,
    max_price: Optional[float] = None,
    limit: int = 9,
) -> list[dict]:
    """Fetch up to `limit` real Nawy listings with exact shareLink URLs from __NEXT_DATA__."""
    cache_key = ("nawy", (query or "").lower().strip(), bedrooms, max_price, limit)
    cached = _LIVE_PORTAL_CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < _CACHE_TTL_SECONDS:
        return list(cached[1])

    items: list[dict] = []
    q_enc = quote_plus(query or "New Cairo")
    urls_to_try = [
        f"https://www.nawy.com/search?category=property&search={q_enc}",
        "https://www.nawy.com/search?category=property",
    ]
    seen_ids = set()

    with httpx.Client(headers=HEADERS, timeout=10.0, follow_redirects=True) as client:
        for url in urls_to_try:
            if len(items) >= limit:
                break
            try:
                r = client.get(url)
                if r.status_code != 200:
                    continue
                soup = BeautifulSoup(r.text, "html.parser")
                script = soup.find("script", id="__NEXT_DATA__")
                if not script or not script.string:
                    continue
                nd = json.loads(script.string)
                results = (
                    nd.get("props", {})
                    .get("pageProps", {})
                    .get("loadedSearchResultsSSR", {})
                    .get("results", [])
                )
                for row in results:
                    pid = str(row.get("id") or "")
                    share_link = str(row.get("shareLink") or "").strip()
                    if not share_link and row.get("compound", {}).get("slug") and row.get("slug"):
                        share_link = f"https://www.nawy.com/compound/{row['compound']['slug']}/property/{row['slug']}"
                    if not pid or pid in seen_ids or not _is_direct_listing_url(share_link):
                        continue

                    plan = row.get("paymentPlan") or row.get("nawyNowPaymentPlan") or {}
                    price = plan.get("minPrice")
                    beds = row.get("numberOfBedrooms")
                    if bedrooms is not None and beds is not None and int(beds) != int(bedrooms):
                        continue
                    if max_price is not None and price is not None and float(price) > float(max_price):
                        continue

                    seen_ids.add(pid)
                    area_obj = row.get("area") or {}
                    compound_obj = row.get("compound") or {}
                    location_str = ", ".join(p for p in [compound_obj.get("name"), area_obj.get("name")] if p) or "Egypt"
                    down_pct = plan.get("downPaymentPercentage")
                    years = plan.get("numberOfInstallmentYears")
                    pay_str = f"{down_pct}% Down / {years} Yrs" if down_pct is not None and years else "Installments"

                    items.append(
                        {
                            "property_id": f"NAWY-{pid}",
                            "title": row.get("title") or f"Nawy {row.get('propertyType', 'Unit')}",
                            "property_type": row.get("propertyType") or "Apartment",
                            "location": location_str,
                            "price": float(price) if price else None,
                            "area_sqm": float(row["unitArea"]) if row.get("unitArea") else None,
                            "bedrooms": int(beds) if beds is not None else None,
                            "bathrooms": int(row["numberOfBathrooms"]) if row.get("numberOfBathrooms") is not None else None,
                            "payment_method": pay_str,
                            "source": "Nawy",
                            "source_type": "website",
                            "url": share_link,
                        }
                    )
                    if len(items) >= limit:
                        break
            except Exception:
                continue
    if items:
        _LIVE_PORTAL_CACHE[cache_key] = (time.time(), list(items))
    return items


def _aqarmap_path_for_query(query: str) -> str:
    q = (query or "").lower()
    if any(k in q for k in ["zayed", "زايد"]):
        return "https://aqarmap.com.eg/en/for-sale/apartment/giza/sheikh-zayed/"
    if any(k in q for k in ["october", "أكتوبر", "اكتوبر"]):
        return "https://aqarmap.com.eg/en/for-sale/apartment/giza/6th-of-october/"
    if any(k in q for k in ["maadi", "المعادي"]):
        return "https://aqarmap.com.eg/en/for-sale/apartment/cairo/maadi/"
    if any(k in q for k in ["madinaty", "مدينتي"]):
        return "https://aqarmap.com.eg/en/for-sale/apartment/cairo/madinaty/"
    if any(k in q for k in ["villa", "فيلا"]):
        return "https://aqarmap.com.eg/en/for-sale/villa/cairo/new-cairo/"
    return "https://aqarmap.com.eg/en/for-sale/apartment/cairo/new-cairo/"


def _scrape_aqarmap_listings(
    query: str,
    bedrooms: Optional[int] = None,
    max_price: Optional[float] = None,
    limit: int = 9,
) -> list[dict]:
    """Fetch up to `limit` real Aqarmap listings with exact /en/listing/ URLs."""
    cache_key = ("aqarmap", (query or "").lower().strip(), bedrooms, max_price, limit)
    cached = _LIVE_PORTAL_CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < _CACHE_TTL_SECONDS:
        return list(cached[1])

    items: list[dict] = []
    target_url = _aqarmap_path_for_query(query)
    seen_hrefs = set()

    with httpx.Client(headers=HEADERS, timeout=10.0, follow_redirects=True) as client:
        try:
            r = client.get(target_url)
            if r.status_code != 200:
                return items
            soup = BeautifulSoup(r.text, "html.parser")
            for anchor in soup.find_all("a", href=True):
                href = str(anchor["href"]).strip()
                if "/en/listing/" not in href:
                    continue
                full_url = href if href.startswith("http") else f"https://aqarmap.com.eg{href}"
                if full_url in seen_hrefs or not _is_direct_listing_url(full_url):
                    continue
                seen_hrefs.add(full_url)

                card_text = anchor.get_text(" ", strip=True)
                if not card_text and anchor.parent:
                    card_text = anchor.parent.get_text(" ", strip=True)

                price_match = re.search(r"([\d,]{6,})\s*(?:EGP|جنيه)", card_text, re.IGNORECASE)
                parsed_price = float(price_match.group(1).replace(",", "")) if price_match else None
                if max_price is not None and parsed_price is not None and parsed_price > float(max_price):
                    continue

                area_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:m²|sqm|م²)", card_text, re.IGNORECASE)
                parsed_area = float(area_match.group(1)) if area_match else None

                id_match = re.search(r"/en/listing/(\d+)", full_url)
                pid = f"AQAR-{id_match.group(1)}" if id_match else f"AQAR-{len(items)+1}"
                title = (card_text[:95] if card_text else full_url.split("/")[-2].replace("-", " ").title())

                items.append(
                    {
                        "property_id": pid,
                        "title": title,
                        "property_type": "Villa" if "villa" in full_url.lower() else "Apartment",
                        "location": query.title() if query else "New Cairo",
                        "price": parsed_price,
                        "area_sqm": parsed_area,
                        "bedrooms": bedrooms,
                        "bathrooms": None,
                        "payment_method": "Installments / Cash",
                        "source": "Aqarmap",
                        "source_type": "website",
                        "url": full_url,
                    }
                )
                if len(items) >= limit:
                    break
        except Exception:
            pass
    if items:
        _LIVE_PORTAL_CACHE[cache_key] = (time.time(), list(items))
    return items


def _normalize_requested_sources(sources: Optional[list[str]]) -> set[str]:
    if not sources:
        return {"csv", "property finder", "nawy", "aqarmap"}
    normalized = set()
    for s in sources:
        low = str(s).strip().lower()
        if "csv" in low or "file" in low:
            normalized.add("csv")
        if "property" in low or "pf" == low:
            normalized.add("property finder")
        if "nawy" in low:
            normalized.add("nawy")
        if "aqar" in low:
            normalized.add("aqarmap")
    return normalized or {"csv", "property finder", "nawy", "aqarmap"}


def fetch_multi_source_properties(
    query: str,
    per_source_limit: int = 9,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    bedrooms: Optional[int] = None,
    min_area: Optional[float] = None,
    location_keyword: Optional[str] = None,
    property_type: Optional[str] = None,
    sources: Optional[list[str]] = None,
    include_live: bool = True,
) -> list[dict]:
    """Fetch up to `per_source_limit` (default 9) properties from each requested source."""
    active = _normalize_requested_sources(sources)
    combined: list[dict] = []

    if "csv" in active or "property finder" in active:
        docs = retrieve_properties(
            query=query,
            k=per_source_limit,
            min_price=min_price,
            max_price=max_price,
            bedrooms=bedrooms,
            min_area=min_area,
            location_keyword=location_keyword,
            property_type=property_type,
        )
        pf_url_map = _get_pf_detail_url_map() if "property finder" in active else {}

        if "csv" in active:
            for d in docs[:per_source_limit]:
                m = dict(d.metadata)
                m["source_type"] = "csv"
                m["url"] = None
                m["source"] = "CSV Dataset"
                m.setdefault("source_file", str(PROCESSED_JSON_PATH))
                m.setdefault("chunk_id", f"{m.get('property_id', 'prop')}::chunk_0")
                m.setdefault("chunk_text", d.page_content)
                combined.append(m)

        if "property finder" in active:
            pf_count = 0
            for d in docs:
                m = dict(d.metadata)
                pid = str(m.get("property_id") or "")
                direct_url = str(m.get("url") or "").strip()
                if not _is_direct_listing_url(direct_url):
                    direct_url = pf_url_map.get(pid, "")
                if _is_direct_listing_url(direct_url):
                    m["property_id"] = f"PF-{pid}" if not pid.startswith("PF-") else pid
                    m["source"] = "Property Finder"
                    m["source_type"] = "website"
                    m["url"] = direct_url
                    combined.append(m)
                    pf_count += 1
                    if pf_count >= per_source_limit:
                        break

    if include_live:
        if "nawy" in active:
            combined.extend(
                _scrape_nawy_listings(
                    query=query,
                    bedrooms=bedrooms,
                    max_price=max_price,
                    limit=per_source_limit,
                )
            )
        if "aqarmap" in active:
            combined.extend(
                _scrape_aqarmap_listings(
                    query=query,
                    bedrooms=bedrooms,
                    max_price=max_price,
                    limit=per_source_limit,
                )
            )

    return combined


@tool
def search_egypt_properties(
    query: str,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    bedrooms: Optional[int] = None,
    min_area: Optional[float] = None,
    location_keyword: Optional[str] = None,
    property_type: Optional[str] = None,
    sources: Optional[list[str]] = None,
    per_source_limit: int = 9,
) -> str:
    """
    Search CSV/Qdrant dataset AND live websites (Nawy, Aqarmap, Property Finder) for properties.
    Returns up to `per_source_limit` (default 9) listings from each source with exact URLs or CSV chunks.
    Pass `sources` (e.g. ["Nawy", "Aqarmap"]) when the user asks for specific websites or CSV.
    """
    combined = fetch_multi_source_properties(
        query=query,
        per_source_limit=per_source_limit,
        min_price=min_price,
        max_price=max_price,
        bedrooms=bedrooms,
        min_area=min_area,
        location_keyword=location_keyword,
        property_type=property_type,
        sources=sources,
        include_live=True,
    )
    sid = _CURRENT_SESSION_CTX.get()
    with _SESSION_META_LOCK:
        _SESSION_META_STORE[sid] = combined

    if not combined:
        return "No matching properties found in the requested sources."

    lines = []
    for i, m in enumerate(combined, 1):
        if m.get("source_type") == "website" and m.get("url"):
            resource_info = f"Resource: Website ({m.get('source')}) | Exact URL: {m.get('url')}"
        else:
            resource_info = (
                f"Resource: CSV File ({m.get('source_file')}) | "
                f"Chunk ID: {m.get('chunk_id')}"
            )
        lines.append(
            f"[Property #{i}] ID: {m.get('property_id')} | Title: {m.get('title')} | "
            f"Location: {m.get('location')} | Price: {m.get('price')} EGP | "
            f"Area: {m.get('area_sqm')} sqm | Beds: {m.get('bedrooms')} | {resource_info}"
        )
    return "\n".join(lines)


@tool
def compare_properties(
    property_ids: Optional[list[str]] = None,
    query: Optional[str] = None,
) -> str:
    """Compare 2 or more properties side-by-side (price, price/sqm, area, bedrooms, installment, and CSV/website resource)."""
    candidates = get_last_retrieved_meta()
    if not candidates:
        search_egypt_properties.invoke({"query": query or "Apartment in New Cairo"})
        candidates = get_last_retrieved_meta()

    if property_ids:
        id_set = {str(pid).strip() for pid in property_ids}
        selected = [p for p in candidates if str(p.get("property_id")) in id_set]
        if len(selected) < 2:
            selected = candidates[:4]
    else:
        selected = candidates[:4]

    if len(selected) < 2:
        return "Need at least 2 properties to compare. Try searching with broader criteria first."

    rows = [
        "| Property | Resource | Price (EGP) | Area (m²) | Price/m² | Beds/Baths | 10% Down | 8-Yr Monthly |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    best_price_prop = None
    best_ppsqm_prop = None

    for p in selected:
        price = float(p.get("price") or 0)
        area = float(p.get("area_sqm") or 0)
        ppsqm = (price / area) if (price > 0 and area > 0) else 0
        down = price * 0.10
        monthly = (price - down) / 96.0 if price > 0 else 0

        if price > 0 and (best_price_prop is None or price < float(best_price_prop.get("price") or 0)):
            best_price_prop = p
        if ppsqm > 0 and (
            best_ppsqm_prop is None
            or ppsqm < (float(best_ppsqm_prop.get("price") or 0) / float(best_ppsqm_prop.get("area_sqm") or 1))
        ):
            best_ppsqm_prop = p

        res_label = (
            f"Website ({p.get('source')})"
            if p.get("source_type") == "website" and p.get("url")
            else f"CSV ({p.get('chunk_id') or p.get('property_id')})"
        )
        rows.append(
            f"| **{str(p.get('title', 'Unit'))[:40]}** (`{p.get('property_id')}`) | {res_label} | "
            f"{f'{price:,.0f}' if price else 'N/A'} | {area if area else 'N/A'} | "
            f"{f'{ppsqm:,.0f}' if ppsqm else 'N/A'} | "
            f"{p.get('bedrooms', '-')}/{p.get('bathrooms', '-')} | "
            f"{f'{down:,.0f}' if down else 'N/A'} | {f'{monthly:,.0f}' if monthly else 'N/A'} |"
        )

    summary = []
    if best_price_prop:
        summary.append(
            f"- **Lowest Total Price:** `{best_price_prop.get('property_id')}` "
            f"({best_price_prop.get('title')}) at **{float(best_price_prop.get('price')):,.0f} EGP**"
        )
    if best_ppsqm_prop:
        best_val = float(best_ppsqm_prop.get("price")) / float(best_ppsqm_prop.get("area_sqm"))
        summary.append(
            f"- **Best Value per m²:** `{best_ppsqm_prop.get('property_id')}` "
            f"({best_ppsqm_prop.get('title')}) at **{best_val:,.0f} EGP/m²**"
        )

    return "\n".join(rows) + ("\n\n" + "\n".join(summary) if summary else "")


@tool
def calculate_mortgage_installment(
    total_price: float,
    down_payment_percent: float = 10.0,
    years: int = 8,
    annual_interest_rate: float = 0.0,
) -> str:
    """Calculate down payment and monthly/quarterly installments in EGP."""
    down_payment = total_price * (down_payment_percent / 100.0)
    principal = total_price - down_payment
    months = years * 12
    monthly = (
        principal / months
        if annual_interest_rate <= 0
        else principal
        * (((annual_interest_rate / 100.0) / 12.0) * (1 + ((annual_interest_rate / 100.0) / 12.0)) ** months)
        / ((1 + ((annual_interest_rate / 100.0) / 12.0)) ** months - 1)
    )
    return (
        f"Total Price: {total_price:,.0f} EGP\n"
        f"Down Payment ({down_payment_percent}%): {down_payment:,.0f} EGP\n"
        f"Monthly Installment ({years} yrs): {monthly:,.0f} EGP/month ({monthly * 3:,.0f} EGP/quarter)"
    )


@tool
def submit_property_purchase_order(
    property_id: str,
    property_title: str,
    price_egp: float,
    source_portal: str = "CSV Dataset",
    buyer_name: str = "Valued Buyer",
    buyer_phone: str = "+201000000000",
    payment_plan: str = "10% Down Payment - 8 Years Installments",
    listing_url: str = "",
    source_type: str = "auto",
) -> str:
    """
    Execute a buying/reservation action for a property.
    - If the property is from a website with a direct listing URL, returns that exact listing URL.
    - If the property is from a CSV file, returns the exact file path, chunk ID, and file chunk text.
    """
    ORDERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    orders = get_purchase_orders()

    matched = next(
        (m for m in get_last_retrieved_meta() if str(m.get("property_id")) == str(property_id)),
        None,
    )
    resolved_url = listing_url if _is_direct_listing_url(listing_url) else (
        matched.get("url") if matched and _is_direct_listing_url(matched.get("url")) else ""
    )
    resolved_source_type = (
        "website"
        if resolved_url
        else (matched.get("source_type") if matched else (source_type if source_type != "auto" else "csv"))
    )

    csv_info = None
    if resolved_source_type == "csv":
        if matched and matched.get("chunk_text"):
            csv_info = {
                "source_file": matched.get("source_file") or str(PROCESSED_JSON_PATH),
                "chunk_id": matched.get("chunk_id") or f"{property_id}::chunk_0",
                "chunk_text": matched.get("chunk_text"),
            }
        else:
            csv_info = _lookup_csv_chunk(property_id) or {
                "source_file": str(PROCESSED_JSON_PATH),
                "chunk_id": f"{property_id}::chunk_0",
                "chunk_text": f"Property ID: {property_id} | Title: {property_title} | Price: {price_egp:,.0f} EGP",
            }

    order_id = f"ORD-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    down_payment = price_egp * 0.10
    monthly = (price_egp - down_payment) / (8 * 12)

    order_record = {
        "order_id": order_id,
        "timestamp": datetime.now().isoformat(),
        "property_id": property_id,
        "property_title": property_title,
        "source_portal": source_portal,
        "source_type": resolved_source_type,
        "price_egp": price_egp,
        "down_payment_egp": down_payment,
        "estimated_monthly_egp": round(monthly, 2),
        "payment_plan": payment_plan,
        "buyer_name": buyer_name,
        "buyer_phone": buyer_phone,
        "portal_checkout_url": resolved_url or None,
        "source_file": csv_info["source_file"] if csv_info else None,
        "chunk_id": csv_info["chunk_id"] if csv_info else None,
        "chunk_text": csv_info["chunk_text"] if csv_info else None,
        "status": "RESERVED_PENDING_CONTRACT",
    }
    orders.append(order_record)
    ORDERS_FILE.write_text(json.dumps(orders, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "✅ **Purchase Reservation Confirmed!**",
        f"- **Order ID:** `{order_id}`",
        f"- **Property:** {property_title} (ID: `{property_id}`)",
        f"- **Resource Type:** {'🌐 Website (' + source_portal + ')' if resolved_source_type == 'website' else '📄 CSV File'}",
        f"- **Total Price:** {price_egp:,.0f} EGP",
        f"- **Booking Down Payment (10%):** {down_payment:,.0f} EGP",
        f"- **Monthly Installment (8 Yrs):** {monthly:,.0f} EGP/month",
    ]

    if resolved_source_type == "website" and resolved_url:
        lines.append(f"- **Exact Listing Link:** [{resolved_url}]({resolved_url})")
    elif csv_info:
        lines.append(f"- **Source File:** `{csv_info['source_file']}`")
        lines.append(f"- **Chunk ID:** `{csv_info['chunk_id']}`")
        lines.append(f"- **File Chunk:**\n```text\n{csv_info['chunk_text']}\n```")

    lines.append("- **Status:** Saved to `data/orders/purchase_orders.json`.")
    return "\n".join(lines)
