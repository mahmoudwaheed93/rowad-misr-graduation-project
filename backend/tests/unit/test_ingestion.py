from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from app.rag.chunking import chunk_text, load_property_documents
from app.rag.ingestion import (
    _clean_number,
    _parse_amenities,
    detect_source,
    ingest_all_sources,
    normalize_row,
)


def test_clean_number_and_parse_amenities_helpers() -> None:
    assert _clean_number("٥٫٥ مليون") == pytest.approx(5_500_000.0)
    assert _clean_number("3,200,000") == pytest.approx(3_200_000.0)
    assert _clean_number("٣ غرف", as_int=True) == 3
    assert _clean_number("Studio", as_int=True) == 0
    assert _clean_number("استوديو", as_int=True) == 0
    assert _clean_number("N/A") is None
    assert _clean_number(float("nan")) is None

    assert _parse_amenities("['Pool', 'Security', 'pool']") == ["Pool", "Security"]
    assert _parse_amenities("Gym, Garden | Parking; gym") == ["Gym", "Garden", "Parking"]
    assert _parse_amenities(None) == []


def test_detect_source_from_url_and_source_columns() -> None:
    assert detect_source({"detail_url": "https://www.propertyfinder.eg/en/plp/1"}) == "Property Finder"
    assert detect_source({"url": "https://www.nawy.com/compound/123"}) == "Nawy"
    assert detect_source({"link": "https://aqarmap.com.eg/en/listing/9"}) == "Aqarmap"
    assert detect_source({"source": "Nawy"}) == "Nawy"
    assert detect_source({"title": "Plain CSV row"}) == "Property Finder"


def test_normalize_row_keeps_sale_and_monthly_rent_units_separate() -> None:
    sale = normalize_row(
        {
            "listing_id": "SALE-1",
            "title": "Sale apartment",
            "category": "buy",
            "offering_type": "Residential for Sale",
            "price_period": "sell",
            "property_type": "Apartment",
            "location_full": "New Cairo",
            "price_egp": 6_000_000,
            "area_value": 150,
        },
        1,
    )
    rent = normalize_row(
        {
            "listing_id": "RENT-1",
            "title": "Rent apartment",
            "category": "rent",
            "offering_type": "Residential for Rent",
            "price_period": "monthly",
            "property_type": "Apartment",
            "location_full": "New Cairo",
            "price_egp": 100_000,
            "area_value": 100,
        },
        2,
    )

    assert sale["transaction_type"] == "sale"
    assert sale["price_period"] == "one_time"
    assert sale["price_per_sqm"] == 40_000
    assert rent["transaction_type"] == "rent"
    assert rent["price_period"] == "monthly"
    assert rent["price_per_sqm"] == 1_000
    assert rent["property_type"] == "Apartment"


def test_ingest_all_sources_missing_csv_raises(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.csv"
    out = tmp_path / "out.json"
    with pytest.raises(FileNotFoundError):
        ingest_all_sources(csv_path=str(missing), output_path=str(out))


def test_ingest_all_sources_filtering_dedup_price_per_sqm_and_provenance(tmp_path: Path) -> None:
    csv_path = tmp_path / "raw_listings.csv"
    output_path = tmp_path / "processed.json"

    rows = [
        # 1. Rejected: missing price
        {
            "property_id": "BAD-1",
            "title": "No Price Apartment",
            "location": "New Cairo",
            "price": None,
            "area_sqm": 120,
            "bedrooms": 2,
            "detail_url": "",
        },
        # 2. Rejected: low price (< 50,000 EGP)
        {
            "property_id": "BAD-2",
            "title": "Rent or Low Price",
            "location": "Maadi",
            "price": 15_000,
            "area_sqm": 100,
            "bedrooms": 2,
            "detail_url": "",
        },
        # 3. Rejected: missing location
        {
            "property_id": "BAD-3",
            "title": "No Location Villa",
            "location": "Unknown",
            "price": 8_000_000,
            "area_sqm": 300,
            "bedrooms": 4,
            "detail_url": "",
        },
        # 4. Valid CSV listing (no URL -> source_type="csv", source_file=csv_path)
        {
            "property_id": "CSV-1",
            "title": "شَقَّةُ ٣ غُرفٍ في التَّجَمُّعُ",
            "property_type": "Apartment",
            "location": "New Cairo",
            "price": 6_000_000,
            "area_sqm": 150,
            "bedrooms": 3,
            "bathrooms": 2,
            "amenities": "['Security', 'Parking']",
            "description": "شَـقَّـةٌ فاخرة تشطيب سوبر لوكس",
            "detail_url": "",
        },
        # 5. Duplicate CSV listing (same normalized title, price, location, no URL)
        {
            "property_id": "CSV-1-DUP",
            "title": "شقه 3 غرف في التجمع",
            "property_type": "Apartment",
            "location": "NEW CAIRO",
            "price": 6_000_000,
            "area_sqm": 150,
            "bedrooms": 3,
            "bathrooms": 2,
            "detail_url": "",
        },
        # 6. Valid website listing (Nawy URL -> source_type="website", source="Nawy")
        {
            "property_id": "WEB-1",
            "title": "Luxury Villa in Sheikh Zayed",
            "property_type": "Villa",
            "location": "Sheikh Zayed",
            "price": "15,000,000",
            "area_sqm": 300,
            "bedrooms": 4,
            "bathrooms": 4,
            "detail_url": "https://www.nawy.com/property/web-1",
        },
        # 7. Duplicate website listing (same URL, different path casing + surrounding spaces)
        {
            "property_id": "WEB-1-DUP",
            "title": "Duplicate URL Villa",
            "property_type": "Villa",
            "location": "Sheikh Zayed",
            "price": 15_500_000,
            "area_sqm": 310,
            "bedrooms": 4,
            "detail_url": "  https://www.nawy.com/Property/WEB-1  ",
        },
    ]
    pd.DataFrame(rows).to_csv(csv_path, index=False, encoding="utf-8")

    records = ingest_all_sources(csv_path=str(csv_path), output_path=str(output_path))
    assert len(records) == 2
    assert output_path.exists()

    written = json.loads(output_path.read_text(encoding="utf-8"))
    assert len(written) == 2

    csv_rec = records[0]["metadata"]
    assert csv_rec["property_id"] == "CSV-1"
    assert csv_rec["price"] == 6_000_000.0
    assert csv_rec["area_sqm"] == 150.0
    assert csv_rec["price_per_sqm"] == 40_000.0
    assert csv_rec["source_type"] == "csv"
    assert csv_rec["url"] is None
    assert csv_rec["source_file"] == str(csv_path)
    assert csv_rec["amenities"] == ["Security", "Parking"]

    web_rec = records[1]["metadata"]
    assert web_rec["property_id"] == "WEB-1"
    assert web_rec["source"] == "Nawy"
    assert web_rec["source_type"] == "website"
    assert web_rec["url"] == "https://www.nawy.com/property/web-1"
    assert web_rec["source_file"] is None
    assert web_rec["price_per_sqm"] == 50_000.0


def test_ingest_location_fallback_and_missing_area_price_per_sqm(tmp_path: Path) -> None:
    csv_path = tmp_path / "fallback_loc.csv"
    output_path = tmp_path / "fallback_out.json"
    pd.DataFrame(
        [
            {
                "id": "LOC-1",
                "title": "Compound Unit",
                "compound": "Madinaty",
                "city": "New Cairo",
                "governorate": "Cairo",
                "price": "٥ مليون",
                "area": None,
                "beds": "٣",
            }
        ]
    ).to_csv(csv_path, index=False, encoding="utf-8")

    records = ingest_all_sources(csv_path=str(csv_path), output_path=str(output_path))
    assert len(records) == 1
    meta = records[0]["metadata"]
    assert meta["location"] == "Madinaty, New Cairo, Cairo"
    assert meta["price"] == 5_000_000.0
    assert meta["bedrooms"] == 3
    assert meta["price_per_sqm"] is None


def test_chunk_text_and_load_property_documents_normalizes_content_preserving_metadata(
    tmp_path: Path,
) -> None:
    assert chunk_text("") == []
    with pytest.raises(ValueError):
        chunk_text("abc", chunk_size=0)
    with pytest.raises(ValueError):
        chunk_text("abc", chunk_size=10, overlap=10)

    chunks = chunk_text("0123456789abcdefghij", chunk_size=10, overlap=2)
    assert chunks == ["0123456789", "89abcdefgh", "ghij"]

    json_path = tmp_path / "property_documents.json"
    raw_items = [
        {
            "id": "PROP-AR-1",
            "page_content": "Title: شَقَّةٌ في القَاهِرَةِ الجَدِيدَةِ\nLocation: التَّجَمُّعُ الخامس\nPrice: 5,000,000 EGP\nBedrooms: ٣",
            "metadata": {
                "property_id": "PROP-AR-1",
                "title": "شَقَّةٌ في القَاهِرَةِ الجَدِيدَةِ",
                "location": "التَّجَمُّعُ الخامس",
                "price": 5_000_000.0,
                "bedrooms": 3,
                "source": "Property Finder",
                "source_type": "csv",
                "url": None,
                "source_file": "../data/raw/properties.csv",
            },
        },
        {
            "id": "PROP-LONG-2",
            "page_content": (
                "Title: Spacious Villa in Zayed\nLocation: Sheikh Zayed\nDescription: "
                + ("Prime corner villa with landscaped garden and private pool. " * 30)
            ),
            "metadata": {
                "property_id": "PROP-LONG-2",
                "title": "Spacious Villa in Zayed",
                "location": "Sheikh Zayed",
                "price": 18_000_000.0,
                "source": "Nawy",
                "url": "https://www.nawy.com/property/prop-long-2",
            },
        },
    ]
    json_path.write_text(json.dumps(raw_items, ensure_ascii=False), encoding="utf-8")

    docs = load_property_documents(
        json_path=json_path,
        chunk_long_descriptions=True,
        max_chunk_size=350,
        chunk_overlap=50,
    )

    ar_docs = [d for d in docs if d.metadata["property_id"] == "PROP-AR-1"]
    assert len(ar_docs) == 1
    ar_doc = ar_docs[0]
    # page_content is normalized (lowercase, Arabic digits & diacritics/taa-marbuta normalized)
    assert "شقه في القاهره الجديده" in ar_doc.page_content
    assert "التجمع الخامس" in ar_doc.page_content
    assert "bedrooms: 3" in ar_doc.page_content
    # Display metadata keeps original un-normalized strings and CSV provenance
    assert ar_doc.metadata["title"] == "شَقَّةٌ في القَاهِرَةِ الجَدِيدَةِ"
    assert ar_doc.metadata["location"] == "التَّجَمُّعُ الخامس"
    assert ar_doc.metadata["source_type"] == "csv"
    assert ar_doc.metadata["url"] is None
    assert ar_doc.metadata["source_file"] == "../data/raw/properties.csv"
    assert ar_doc.metadata["chunk_id"] == "PROP-AR-1::chunk_0"
    assert "شَقَّةٌ" in ar_doc.metadata["chunk_text"]

    long_docs = [d for d in docs if d.metadata["property_id"] == "PROP-LONG-2"]
    assert len(long_docs) > 1
    for idx, chunk_doc in enumerate(long_docs):
        assert chunk_doc.metadata["chunk_index"] == idx
        assert chunk_doc.metadata["total_chunks"] == len(long_docs)
        assert chunk_doc.metadata["chunk_id"] == f"PROP-LONG-2::chunk_{idx}"
        assert chunk_doc.metadata["source_type"] == "website"
        assert chunk_doc.metadata["url"] == "https://www.nawy.com/property/prop-long-2"
        assert "title: spacious villa in zayed" in chunk_doc.page_content
