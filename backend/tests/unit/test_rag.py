from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import NAMESPACE_DNS, uuid5

import pytest
from langchain_core.documents import Document
from qdrant_client.http import models as rest

from app.core.config import settings
from app.rag import indexing as indexing_mod
from app.rag import rerank as rerank_mod
from app.rag import retrieval as retrieval_mod
from app.rag.indexing import index_properties
from app.rag.rerank import rerank
from app.rag.retrieval import (
    build_qdrant_filter,
    doc_to_property,
    evaluate_property,
    get_location_price_stats,
    get_market_stats,
    get_property,
    retrieve_properties,
)
from app.schemas.contract import EvaluatePropertyRequest, Property


def _make_sample_properties() -> list[Property]:
    return [
        Property(
            property_id="NC-1",
            title="New Cairo Apartment 1",
            transaction_type="sale",
            price_period="one_time",
            property_type="Apartment",
            location="Fifth Settlement, New Cairo",
            price=4_000_000.0,
            area_sqm=100.0,
            bedrooms=2,
            bathrooms=2,
            source="Property Finder",
            source_type="csv",
            source_file="../data/raw/properties.csv",
        ),
        Property(
            property_id="NC-2",
            title="شقة بالتجمع الخامس",
            transaction_type="sale",
            price_period="one_time",
            property_type="Apartment",
            location="التجمع الخامس",
            price=6_000_000.0,
            area_sqm=150.0,
            bedrooms=3,
            bathrooms=2,
            source="Nawy",
            source_type="website",
            url="https://www.nawy.com/property/nc-2",
        ),
        Property(
            property_id="NC-3",
            title="Large Apartment New Cairo",
            transaction_type="sale",
            price_period="one_time",
            property_type="Apartment",
            location="New Cairo",
            price=8_000_000.0,
            area_sqm=200.0,
            bedrooms=3,
            bathrooms=3,
            source="Property Finder",
            source_type="csv",
            source_file="../data/raw/properties.csv",
        ),
        Property(
            property_id="NC-V1",
            title="Corner Villa New Cairo",
            transaction_type="sale",
            price_period="one_time",
            property_type="Villa",
            location="New Cairo",
            price=18_000_000.0,
            area_sqm=300.0,
            bedrooms=4,
            bathrooms=4,
            source="Nawy",
            source_type="website",
            url="https://www.nawy.com/property/nc-v1",
        ),
        Property(
            property_id="SZ-1",
            title="Sheikh Zayed Villa",
            transaction_type="sale",
            price_period="one_time",
            property_type="Villa",
            location="الشيخ زايد",
            price=15_000_000.0,
            area_sqm=300.0,
            bedrooms=4,
            bathrooms=4,
            source="Aqarmap",
            source_type="website",
            url="https://aqarmap.com.eg/en/listing/sz-1",
        ),
    ]


def test_build_qdrant_filter_empty_and_strict_ranges_and_aliases() -> None:
    assert build_qdrant_filter() is None

    flt = build_qdrant_filter(
        min_price=2_000_000.0,
        max_price=8_000_000.0,
        min_bedrooms=3,
        min_area=140.0,
        location_keyword="التجمع الخامس",
        property_type="Apartment",
        sources=["Property Finder", "Nawy"],
        transaction_type="rent",
    )
    assert flt is not None
    must = list(flt.must or [])
    assert len(must) == 8
    assert any(
        isinstance(item, rest.FieldCondition)
        and item.key == "metadata.transaction_type"
        and item.match == rest.MatchValue(value="rent")
        for item in must
    )
    assert any(
        isinstance(item, rest.FieldCondition)
        and item.key == "metadata.price_period"
        and item.match == rest.MatchValue(value="monthly")
        for item in must
    )

    field_conditions = [c for c in must if isinstance(c, rest.FieldCondition)]
    by_key = {c.key: c for c in field_conditions}

    assert by_key["metadata.price"].range == rest.Range(gte=2_000_000.0, lte=8_000_000.0)
    assert by_key["metadata.bedrooms"].range == rest.Range(gte=3)
    assert by_key["metadata.area_sqm"].range == rest.Range(gte=140.0)
    assert by_key["metadata.property_type"].match == rest.MatchText(text="Apartment")
    assert by_key["metadata.source"].match == rest.MatchAny(any=["Property Finder", "Nawy"])

    nested_filters = [c for c in must if isinstance(c, rest.Filter)]
    assert len(nested_filters) == 1
    loc_should = list(nested_filters[0].should or [])
    loc_texts = {cond.match.text for cond in loc_should if isinstance(cond, rest.FieldCondition)}
    assert "التجمع الخامس" in loc_texts
    assert "new cairo" in loc_texts
    assert "fifth settlement" in loc_texts

    single_loc_flt = build_qdrant_filter(location_keyword="Marsa Alam")
    assert single_loc_flt is not None
    assert len(single_loc_flt.must or []) == 1
    only_cond = single_loc_flt.must[0]
    assert isinstance(only_cond, rest.FieldCondition)
    assert only_cond.key == "metadata.location"
    assert only_cond.match == rest.MatchText(text="marsa alam")


def test_retrieve_properties_never_silently_drops_filters_and_deduplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    class EmptyStrictStore:
        def similarity_search_with_score(
            self,
            query: str,
            k: int = 6,
            filter: rest.Filter | None = None,
        ) -> list[tuple[Document, float]]:
            calls.append({"query": query, "k": k, "filter": filter})
            return []

    monkeypatch.setattr(settings, "RERANK_ENABLED", False)
    monkeypatch.setattr(retrieval_mod, "get_vector_store", lambda: EmptyStrictStore())

    empty_res = retrieve_properties(
        "شقة في التجمع الخامس",
        k=4,
        max_price=3_000_000.0,
        min_bedrooms=3,
        location_keyword="New Cairo",
    )
    assert empty_res == []
    # Strict: called exactly once WITH non-null filter, never retried without filters
    assert len(calls) == 1
    assert calls[0]["filter"] is not None
    assert calls[0]["k"] == 4

    # Fallback to similarity_search when similarity_search_with_score is not implemented, still keeping filter
    fallback_calls: list[dict[str, Any]] = []

    class FallbackFilterStore:
        def similarity_search_with_score(
            self,
            query: str,
            k: int = 6,
            filter: rest.Filter | None = None,
        ) -> list[tuple[Document, float]]:
            raise NotImplementedError("no scores")

        def similarity_search(
            self,
            query: str,
            k: int = 6,
            filter: rest.Filter | None = None,
        ) -> list[Document]:
            fallback_calls.append({"query": query, "k": k, "filter": filter})
            return [
                Document(
                    page_content="chunk 0",
                    metadata={"property_id": "PF-1", "title": "Unit 1", "price": 4_000_000},
                ),
                Document(
                    page_content="chunk 1 duplicate",
                    metadata={"property_id": "PF-1", "title": "Unit 1", "price": 4_000_000},
                ),
                Document(
                    page_content="chunk 0 web",
                    metadata={
                        "property_id": "NW-2",
                        "title": "Unit 2",
                        "price": 5_000_000,
                        "url": "https://www.nawy.com/property/nw-2",
                        "source": "Nawy",
                    },
                ),
            ]

    monkeypatch.setattr(retrieval_mod, "get_vector_store", lambda: FallbackFilterStore())
    docs = retrieve_properties("apartment", k=5, min_bedrooms=2)
    assert len(fallback_calls) == 1
    assert fallback_calls[0]["filter"] is not None
    assert [d.metadata["property_id"] for d in docs] == ["PF-1", "NW-2"]
    assert docs[0].metadata["source_type"] == "csv"
    assert docs[0].metadata["url"] is None
    assert docs[1].metadata["source_type"] == "website"
    assert docs[1].metadata["url"] == "https://www.nawy.com/property/nw-2"

    assert retrieve_properties("apartment", k=0) == []


def test_doc_to_property_csv_and_website_provenance() -> None:
    csv_doc = Document(
        page_content="Modern flat in Maadi",
        metadata={
            "property_id": "PF-10",
            "title": "Maadi Flat",
            "property_type": "Apartment",
            "location": "Maadi",
            "price": 5_000_000.0,
            "area_sqm": 125.0,
            "bedrooms": 3,
            "bathrooms": 2,
            "amenities": "Pool, Security",
            "source": "Property Finder",
            "source_file": "../data/raw/properties.csv",
            "chunk_id": "PF-10::chunk_0",
            "relevance_score": 0.87,
        },
    )
    csv_prop = doc_to_property(csv_doc)
    assert csv_prop.property_id == "PF-10"
    assert csv_prop.source_type == "csv"
    assert csv_prop.url is None
    assert csv_prop.source_file == "../data/raw/properties.csv"
    assert csv_prop.price_per_sqm == 40_000.0
    assert csv_prop.amenities == ["Pool", "Security"]
    assert csv_prop.relevance_score == 0.87

    web_doc = Document(
        page_content="Villa in Zayed",
        metadata={
            "property_id": "NW-20",
            "title": "Zayed Villa",
            "location": "Sheikh Zayed",
            "price": 12_000_000.0,
            "area_sqm": 300.0,
            "url": "https://www.nawy.com/property/nw-20",
            "source": "Nawy",
        },
    )
    web_prop = doc_to_property(web_doc)
    assert web_prop.source_type == "website"
    assert web_prop.url == "https://www.nawy.com/property/nw-20"
    assert web_prop.source_file is None
    assert web_prop.price_per_sqm == 40_000.0


def test_rerank_reorders_and_falls_back_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = [
        Document(page_content="low match", metadata={"property_id": "P-1"}),
        Document(page_content="best match", metadata={"property_id": "P-2"}),
        Document(page_content="mid match", metadata={"property_id": "P-3"}),
    ]

    assert rerank("query", [], top_k=2) == []
    assert rerank("query", docs, top_k=0) == []

    class FakeCrossEncoder:
        def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
            assert len(pairs) == 3
            return [0.12345, 0.98765, 0.55556]

    monkeypatch.setattr(rerank_mod, "_model", lambda: FakeCrossEncoder())
    ranked = rerank("villa zayed", docs, top_k=2)
    assert [d.metadata["property_id"] for d in ranked] == ["P-2", "P-3"]
    assert ranked[0].metadata["relevance_score"] == 0.9877
    assert ranked[1].metadata["relevance_score"] == 0.5556

    def _broken_model() -> Any:
        raise RuntimeError("offline model unavailable")

    monkeypatch.setattr(rerank_mod, "_model", _broken_model)
    fallback = rerank("villa zayed", docs, top_k=2)
    assert [d.metadata["property_id"] for d in fallback] == ["P-1", "P-2"]


def test_retrieve_properties_uses_rerank_pool_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_k: list[int] = []
    sample_docs = [
        (Document(page_content="doc A", metadata={"property_id": "A", "title": "A"}), 0.5),
        (Document(page_content="doc B", metadata={"property_id": "B", "title": "B"}), 0.4),
    ]

    class Store:
        def similarity_search_with_score(
            self, query: str, k: int = 6, filter: rest.Filter | None = None
        ) -> list[tuple[Document, float]]:
            captured_k.append(k)
            return sample_docs

    monkeypatch.setattr(settings, "RERANK_ENABLED", True)
    monkeypatch.setattr(retrieval_mod, "get_vector_store", lambda: Store())
    monkeypatch.setattr(
        retrieval_mod,
        "rerank",
        lambda _q, docs, top_k: list(reversed(docs))[:top_k],
    )

    out = retrieve_properties("test", k=2)
    assert captured_k == [8]
    assert [d.metadata["property_id"] for d in out] == ["B", "A"]


def test_retrieve_properties_overfetches_until_it_has_unique_listings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chunks = [
        Document(page_content="A first chunk", metadata={"property_id": "A", "title": "A"}),
        Document(page_content="A second chunk", metadata={"property_id": "A", "title": "A"}),
        Document(page_content="B first chunk", metadata={"property_id": "B", "title": "B"}),
        Document(page_content="C first chunk", metadata={"property_id": "C", "title": "C"}),
    ]
    requested: list[int] = []

    class Store:
        def similarity_search_with_score(
            self, query: str, k: int = 6, filter: rest.Filter | None = None
        ) -> list[tuple[Document, float]]:
            requested.append(k)
            return [(doc, 1.0) for doc in chunks[:k]]

    monkeypatch.setattr(settings, "RERANK_ENABLED", False)
    monkeypatch.setattr(retrieval_mod, "get_vector_store", lambda: Store())

    results = retrieve_properties("apartment", k=3)

    assert requested == [3, 6]
    assert [doc.metadata["property_id"] for doc in results] == ["A", "B", "C"]


def test_get_property_qdrant_and_json_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert get_property("   ") is None

    class QdrantHitClient:
        def scroll(self, **_kwargs: Any) -> tuple[list[Any], Any]:
            point = SimpleNamespace(
                payload={
                    "page_content": "Title: Qdrant Unit",
                    "metadata": {
                        "property_id": "QD-100",
                        "title": "Qdrant Unit",
                        "location": "Maadi",
                        "price": 4_500_000.0,
                        "area_sqm": 150.0,
                        "source": "Property Finder",
                    },
                }
            )
            return ([point], None)

    monkeypatch.setattr(retrieval_mod, "get_qdrant_client", lambda: QdrantHitClient())
    hit = get_property("QD-100")
    assert hit is not None
    assert hit.property_id == "QD-100"
    assert hit.price_per_sqm == 30_000.0

    # Qdrant fails -> fall back to processed JSON
    def _failing_qdrant() -> Any:
        raise ConnectionError("Qdrant down")

    json_file = tmp_path / "processed.json"
    json_file.write_text(
        json.dumps(
            [
                {
                    "id": "JSON-77",
                    "page_content": "Title: JSON Unit",
                    "metadata": {
                        "property_id": "JSON-77",
                        "title": "JSON Unit",
                        "location": "New Cairo",
                        "price": 7_000_000.0,
                        "area_sqm": 175.0,
                        "source": "Nawy",
                        "url": "https://www.nawy.com/property/json-77",
                    },
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(retrieval_mod, "get_qdrant_client", _failing_qdrant)
    monkeypatch.setattr(settings, "PROCESSED_JSON_PATH", str(json_file))

    from_json = get_property("JSON-77")
    assert from_json is not None
    assert from_json.title == "JSON Unit"
    assert from_json.source_type == "website"
    assert get_property("DOES-NOT-EXIST") is None


def test_get_market_stats_and_location_price_stats_and_evaluate_property(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(retrieval_mod, "_load_all_indexed_properties", lambda limit=5000: [])
    empty_stats = get_market_stats()
    assert empty_stats.total_properties == 0
    assert empty_stats.avg_price is None

    empty_loc = get_location_price_stats("New Cairo")
    assert empty_loc.count == 0

    no_data_eval = evaluate_property(
        EvaluatePropertyRequest(location="New Cairo", area_sqm=150.0, asking_price=6_000_000.0)
    )
    assert no_data_eval.verdict == "insufficient_data"
    assert no_data_eval.comparables == []

    sample = _make_sample_properties()
    sample.append(
        Property(
            property_id="NC-R1",
            title="Monthly rental apartment",
            transaction_type="rent",
            price_period="monthly",
            property_type="Apartment",
            location="New Cairo",
            price=100_000.0,
            area_sqm=100.0,
            price_per_sqm=1_000.0,
        )
    )
    monkeypatch.setattr(retrieval_mod, "_load_all_indexed_properties", lambda limit=5000: sample)

    market = get_market_stats()
    assert market.total_properties == 5
    assert market.transaction_type == "sale"
    assert market.median_price == 8_000_000.0
    assert market.avg_price == 10_200_000.0
    assert market.sources == {"Property Finder": 2, "Nawy": 2, "Aqarmap": 1}
    assert market.property_types == {"Apartment": 3, "Villa": 2}
    assert len(market.top_locations) >= 1

    rent_market = get_market_stats(transaction_type="rent")
    assert rent_market.total_properties == 1
    assert rent_market.median_price == 100_000.0
    assert rent_market.price_period == "monthly"

    # Bilingual alias expansion: New Cairo matches Fifth Settlement + التجمع الخامس + New Cairo
    nc_apts = get_location_price_stats("التجمع الخامس", property_type="Apartment")
    assert nc_apts.count == 3
    assert nc_apts.min_price == 4_000_000.0
    assert nc_apts.max_price == 8_000_000.0
    assert nc_apts.median_price == 6_000_000.0
    assert nc_apts.median_price_per_sqm == 40_000.0
    assert nc_apts.avg_price_per_sqm == 40_000.0
    assert nc_apts.p25_price_per_sqm == 40_000.0
    assert nc_apts.p75_price_per_sqm == 40_000.0

    zayed_villas = get_location_price_stats("Sheikh Zayed", property_type="Villa")
    assert zayed_villas.count == 1
    assert zayed_villas.median_price_per_sqm == 50_000.0

    rent_stats = get_location_price_stats("New Cairo", transaction_type="rent")
    assert rent_stats.count == 1
    assert rent_stats.median_price_per_sqm == 1_000.0
    assert rent_stats.price_period == "monthly"

    rent_evaluation = evaluate_property(
        EvaluatePropertyRequest(
            location="New Cairo",
            transaction_type="rent",
            area_sqm=100.0,
            asking_price=100_000.0,
            property_type="Apartment",
        )
    )
    assert rent_evaluation.transaction_type == "rent"
    assert rent_evaluation.sample_confidence == "low"
    assert rent_evaluation.estimated_fair_price == 100_000.0

    # Fair (+2.5%), Below Market (-15%), Above Market (+20%)
    fair = evaluate_property(
        EvaluatePropertyRequest(
            location="New Cairo",
            area_sqm=150.0,
            asking_price=6_150_000.0,
            property_type="Apartment",
            bedrooms=3,
        )
    )
    assert fair.verdict == "fair"
    assert fair.estimated_fair_price == 6_000_000.0
    assert fair.deviation_percent == 2.5
    assert fair.comparable_count == 3
    assert fair.comparables[0].property_id == "NC-2"

    below = evaluate_property(
        EvaluatePropertyRequest(
            location="New Cairo",
            area_sqm=150.0,
            asking_price=5_100_000.0,
            property_type="Apartment",
        )
    )
    assert below.verdict == "below_market"
    assert below.deviation_percent == -15.0

    above = evaluate_property(
        EvaluatePropertyRequest(
            location="New Cairo",
            area_sqm=150.0,
            asking_price=7_200_000.0,
            property_type="Apartment",
        )
    )
    assert above.verdict == "above_market"
    assert above.deviation_percent == 20.0


def test_deterministic_uuid5_indexing_and_batching(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    json_path = tmp_path / "docs.json"
    items = [
        {
            "id": f"PROP-{idx}",
            "page_content": f"Title: Unit {idx}\nLocation: New Cairo\nPrice: {4_000_000 + idx * 100_000} EGP",
            "metadata": {
                "property_id": f"PROP-{idx}",
                "title": f"Unit {idx}",
                "location": "New Cairo",
                "price": 4_000_000.0 + idx * 100_000.0,
                "source": "Property Finder",
            },
        }
        for idx in range(5)
    ]
    json_path.write_text(json.dumps(items), encoding="utf-8")

    monkeypatch.setattr(settings, "PROCESSED_JSON_PATH", str(json_path))

    with pytest.raises(ValueError, match="batch_size"):
        index_properties(batch_size=0)

    recorded_batches: list[list[str]] = []
    lifecycle_events: list[str] = []

    class FakeVectorStore:
        def add_documents(self, documents: list[Document], ids: list[str]) -> None:
            assert len(documents) == len(ids)
            recorded_batches.append(list(ids))

    monkeypatch.setattr(indexing_mod, "ensure_collection", lambda: lifecycle_events.append("ensure"))
    monkeypatch.setattr(indexing_mod, "recreate_collection", lambda: lifecycle_events.append("recreate"))
    monkeypatch.setattr(indexing_mod, "get_vector_store", lambda: FakeVectorStore())

    total_first = index_properties(rebuild_json=False, batch_size=2, recreate=False)
    assert total_first == 5
    assert lifecycle_events == ["ensure"]
    assert [len(b) for b in recorded_batches] == [2, 2, 1]

    flat_ids_first = [pid for batch in recorded_batches for pid in batch]
    expected_ids = [str(uuid5(NAMESPACE_DNS, f"prop_PROP-{idx}::chunk_0")) for idx in range(5)]
    assert flat_ids_first == expected_ids

    # Second run with recreate=True yields identical deterministic UUID5 IDs
    recorded_batches.clear()
    total_second = index_properties(rebuild_json=False, batch_size=2, recreate=True)
    assert total_second == 5
    assert lifecycle_events == ["ensure", "recreate"]
    flat_ids_second = [pid for batch in recorded_batches for pid in batch]
    assert flat_ids_second == flat_ids_first


def test_partial_qdrant_scroll_does_not_return_incomplete_market_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class PartialScrollClient:
        calls = 0

        def scroll(self, **_kwargs: Any) -> tuple[list[Any], Any]:
            self.calls += 1
            if self.calls == 1:
                return ([SimpleNamespace(payload={"metadata": {"property_id": "partial-1"}})], "next")
            raise ConnectionError("Qdrant scroll interrupted")

    monkeypatch.setattr(retrieval_mod, "get_qdrant_client", PartialScrollClient)
    monkeypatch.setattr(
        retrieval_mod,
        "_extract_point_property",
        lambda _payload: Property(property_id="partial-1", title="Partial listing"),
    )
    monkeypatch.setattr(retrieval_mod, "_load_properties_from_json", lambda limit=None: [])

    with pytest.raises(RuntimeError, match="full listing corpus could not be read"):
        retrieval_mod._read_all_indexed_properties()
