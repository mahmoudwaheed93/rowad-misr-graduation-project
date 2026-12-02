from __future__ import annotations

import pytest

from app.rag.normalize import expand_location_aliases, normalize_text, parse_budget


def test_normalize_text_arabic_and_eastern_digits() -> None:
    assert normalize_text("٠١٢٣٤٥٦٧٨٩") == "0123456789"
    assert normalize_text("۰۱۲۳۴۵۶۷۸۹") == "0123456789"
    assert normalize_text("شقة ٣ غرف بسعر ٥٫٥ مليون") == "شقه 3 غرف بسعر 5.5 مليون"
    assert normalize_text("سعر ١٬٢٥٠٬٠٠٠ جنيه") == "سعر 1,250,000 جنيه"


def test_normalize_text_alef_ya_taa_marbuta_diacritics_and_tatweel() -> None:
    assert normalize_text("إبراهيم أحمد آدم") == "ابراهيم احمد ادم"
    assert normalize_text("مبنى سكني في مدينتى") == "مبني سكني في مدينتي"
    assert normalize_text("شقة جديدة في القاهرة الجديدة") == "شقه جديده في القاهره الجديده"
    # Diacritics (tashkeel) and tatweel (kashida) stripped cleanly
    assert normalize_text("شَـقَّـةٌ فَاخِـرَةٌ") == "شقه فاخره"
    assert normalize_text("مَـدِينَـةُ نَـصْـرٍ") == "مدينه نصر"


def test_normalize_text_whitespace_case_and_none() -> None:
    assert normalize_text(None) == ""
    assert normalize_text("   \t\n  ") == ""
    assert normalize_text("  Fifth   Settlement,   NEW CAIRO \n ") == "fifth settlement, new cairo"


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("apartment under 6 million EGP", 6_000_000.0),
        ("Duplex max 12.5m in New Cairo", 12_500_000.0),
        ("studio budget 850k", 850_000.0),
        ("villa for 3,500,000 EGP", 3_500_000.0),
        ("شقة 3 غرف تحت ٧ مليون", 7_000_000.0),
        ("شقة بسعر ٣٫٥ مليون جنيه", 3_500_000.0),
        ("شقة بسعر 3,5 مليون", 3_500_000.0),
        ("شاليه حتى 950 ألف جنيه", 950_000.0),
        ("فيلا بحد أقصى ٥ ملايين", 5_000_000.0),
        ("شقة 3 غرف في التجمع الخامس بـ 4.8 million", 4_800_000.0),
    ],
)
def test_parse_budget_bilingual_multipliers_and_separators(query: str, expected: float) -> None:
    assert parse_budget(query) == pytest.approx(expected)


def test_parse_budget_ignores_bedrooms_bathrooms_and_area_units() -> None:
    assert parse_budget(None) is None
    assert parse_budget("   ") is None
    assert parse_budget("apartment in Maadi") is None
    assert parse_budget("3 bedroom apartment in New Cairo") is None
    assert parse_budget("150 sqm 3 beds 2 baths") is None
    assert parse_budget("150 m2 apartment") is None
    assert parse_budget("150 m² flat") is None
    assert parse_budget("شقة 3 غرف 180 متر 2 حمام") is None


def test_expand_location_aliases_bilingual_and_precision() -> None:
    assert expand_location_aliases(None) == []
    assert expand_location_aliases("   ") == []

    nc_aliases = expand_location_aliases("التجمع الخامس")
    assert "التجمع الخامس" in nc_aliases
    assert "new cairo" in nc_aliases
    assert "fifth settlement" in nc_aliases
    assert "القاهرة الجديدة" in nc_aliases
    # Exact New Cairo match should NOT broaden to generic "cairo"
    assert "cairo" not in nc_aliases

    nc_en_aliases = expand_location_aliases("New Cairo")
    assert nc_en_aliases[0] == "new cairo"
    assert "التجمع الخامس" in nc_en_aliases
    assert "cairo" not in nc_en_aliases

    zayed_aliases = expand_location_aliases("الشيخ زايد")
    assert "sheikh zayed" in zayed_aliases
    assert "الشيخ زايد" in zayed_aliases

    oct_aliases = expand_location_aliases("٦ أكتوبر")
    assert "6 اكتوبر" in oct_aliases
    assert "6th of october" in oct_aliases

    compound_aliases = expand_location_aliases("5th Settlement, New Cairo")
    assert compound_aliases[0] == "5th settlement, new cairo"
    assert "new cairo" in compound_aliases
    assert "التجمع الخامس" in compound_aliases
    assert "cairo" not in compound_aliases

    assert expand_location_aliases("Marsa Alam") == ["marsa alam"]
