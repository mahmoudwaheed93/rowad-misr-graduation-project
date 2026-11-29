"""Offline evaluation suite for Aqar-AI filters, bilingual extraction, and mortgage math."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.rag.retrieval import build_qdrant_filter, _deduplicate_docs
from app.agents.real_estate_agent import _extract_quick_filters
from app.tools.property_tools import calculate_mortgage_installment
from langchain_core.documents import Document


def run_evals() -> None:
    # 1. Qdrant filter construction
    flt = build_qdrant_filter(min_price=2_000_000, max_price=8_000_000, bedrooms=3, location_keyword="New Cairo")
    assert flt is not None and len(flt.must) == 3, f"Expected 3 Qdrant filter conditions, got {len(flt.must) if flt else 0}"

    # 2. Deduplication & score attachment
    d1 = Document(page_content="A", metadata={"property_id": "1", "title": "Unit A"})
    d2 = Document(page_content="A dup", metadata={"property_id": "1", "title": "Unit A"})
    d3 = Document(page_content="B", metadata={"property_id": "2", "title": "Unit B"})
    deduped = _deduplicate_docs([(d1, 0.95), (d2, 0.90), (d3, 0.85)], limit=5)
    assert len(deduped) == 2, f"Expected 2 unique docs, got {len(deduped)}"
    assert deduped[0].metadata["relevance_score"] == 0.95

    # 3. Arabic & English quick-filter extraction
    beds_ar, price_ar = _extract_quick_filters("شقة ٣ غرف في التجمع الخامس تحت 7 مليون")
    assert beds_ar == 3, f"Expected 3 bedrooms for Arabic query, got {beds_ar}"
    assert price_ar == 7_000_000, f"Expected 7,000,000 EGP, got {price_ar}"

    beds_en, price_en = _extract_quick_filters("4 bedroom villa under 12.5m in Zayed")
    assert beds_en == 4 and price_en == 12_500_000

    # 4. Mortgage installment math
    calc = calculate_mortgage_installment.invoke(
        {"total_price": 10_000_000, "down_payment_percent": 10.0, "years": 8, "annual_interest_rate": 0.0}
    )
    assert "1,000,000 EGP" in calc and "93,750 EGP/month" in calc, f"Unexpected calc output: {calc}"

    print("All Aqar-AI offline evaluations passed (4/4).")


if __name__ == "__main__":
    run_evals()
