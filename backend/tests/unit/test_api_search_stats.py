from __future__ import annotations

from collections.abc import Generator
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import health as health_router
from app.api.v1 import search as search_router
from app.api.v1 import stats as stats_router
from app.core import redis_client
from app.core.config import settings
from app.db.session import Base, get_db
from app.main import app
from app.rag import retrieval as retrieval_mod
from app.schemas.contract import (
    LocationPriceStatsOut,
    LocationStatsSummary,
    MarketStatsOut,
    Property,
)


class FakeRedis:
    """Minimal in-memory Redis double supporting ping/get/set/setex."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    def ping(self) -> bool:
        return True

    def get(self, key: str) -> str | None:
        return self.store.get(key)

    def set(self, key: str, value: str) -> bool:
        self.store[key] = value
        return True

    def setex(self, key: str, _ttl: int, value: str) -> bool:
        self.store[key] = value
        return True


@pytest.fixture(autouse=True)
def isolated_search_env(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Prevent real Redis network attempts and reset overrides after every test."""
    redis_client._in_memory_windows.clear()
    redis_client._redis_client = None
    redis_client._last_failure_ts = 0.0
    monkeypatch.setattr(redis_client, "get_redis_client", lambda: None)
    yield
    redis_client._in_memory_windows.clear()
    app.dependency_overrides.clear()


@pytest.fixture()
def db_session_factory() -> Generator[sessionmaker[Session], None, None]:
    """Create an isolated SQLite StaticPool in-memory DB and override FastAPI get_db."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_conn: Any, _record: Any) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    def _override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield TestingSessionLocal
    finally:
        app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(db_session_factory: sessionmaker[Session]) -> TestClient:
    return TestClient(app)


def test_health_all_connected_returns_200_ok(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_qdrant = SimpleNamespace(get_collections=lambda: SimpleNamespace(collections=[]))
    monkeypatch.setattr(health_router, "check_db_connection", lambda: True)
    monkeypatch.setattr(health_router, "get_qdrant_client", lambda: fake_qdrant)
    monkeypatch.setattr(health_router, "get_redis_client", lambda: FakeRedis())

    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == settings.PROJECT_NAME
    assert body["version"] == settings.VERSION
    assert body["env"] == settings.ENV
    assert body["database"] == "connected"
    assert body["qdrant"] == "connected"
    assert body["redis"] == "connected"


def test_health_partial_outage_returns_200_degraded(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _broken_qdrant() -> Any:
        raise ConnectionError("Qdrant down")

    monkeypatch.setattr(health_router, "check_db_connection", lambda: True)
    monkeypatch.setattr(health_router, "get_qdrant_client", _broken_qdrant)
    monkeypatch.setattr(health_router, "get_redis_client", lambda: None)

    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["database"] == "connected"
    assert body["qdrant"] == "unavailable"
    assert body["redis"] == "unavailable"


def test_ready_returns_503_degraded_when_qdrant_raises(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BrokenQdrant:
        def count(self, _collection: str, exact: bool = False) -> Any:
            raise RuntimeError("Qdrant timeout")

    monkeypatch.setattr(health_router, "check_db_connection", lambda: True)
    monkeypatch.setattr(health_router, "get_redis_client", lambda: FakeRedis())
    monkeypatch.setattr(health_router, "get_qdrant_client", lambda: BrokenQdrant())

    resp = client.get("/ready")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["points"] == 0
    assert body["database"] == "connected"
    assert body["redis"] == "connected"
    assert "Qdrant unavailable" in (body["error"] or "")


def test_ready_returns_ready_and_empty_index(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(health_router, "check_db_connection", lambda: True)
    monkeypatch.setattr(health_router, "get_redis_client", lambda: FakeRedis())

    class ReadyQdrant:
        def __init__(self, count: int) -> None:
            self._count = count

        def count(self, _collection: str, exact: bool = False) -> Any:
            return SimpleNamespace(count=self._count)

    monkeypatch.setattr(health_router, "get_qdrant_client", lambda: ReadyQdrant(250))
    ready_resp = client.get("/ready")
    assert ready_resp.status_code == 200
    assert ready_resp.json() == {
        "status": "ready",
        "points": 250,
        "database": "connected",
        "redis": "connected",
        "error": None,
    }

    monkeypatch.setattr(health_router, "get_qdrant_client", lambda: ReadyQdrant(0))
    empty_resp = client.get("/ready")
    assert empty_resp.status_code == 200
    assert empty_resp.json() == {
        "status": "empty_index",
        "points": 0,
        "database": "connected",
        "redis": "connected",
        "error": None,
    }


def test_search_validation_errors_return_422(client: TestClient) -> None:
    short_query = client.post("/api/v1/search", json={"query": "a"})
    assert short_query.status_code == 422

    inverted_price = client.post(
        "/api/v1/search",
        json={"query": "villa zayed", "min_price": 8_000_000, "max_price": 5_000_000},
    )
    assert inverted_price.status_code == 422

    bad_k = client.post("/api/v1/search", json={"query": "apartment maadi", "k": 99})
    assert bad_k.status_code == 422


def test_search_mocked_results_and_redis_cache_hit(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_redis = FakeRedis()
    monkeypatch.setattr(redis_client, "get_redis_client", lambda: fake_redis)

    retrieval_calls: list[dict[str, Any]] = []

    def _fake_retrieve(**kwargs: Any) -> list[Document]:
        retrieval_calls.append(kwargs)
        return [
            Document(
                page_content="Modern apartment in Fifth Settlement New Cairo",
                metadata={
                    "property_id": "PF-101",
                    "title": "Modern Apartment in Fifth Settlement",
                    "property_type": "Apartment",
                    "location": "New Cairo",
                    "price": 6_000_000.0,
                    "area_sqm": 150.0,
                    "bedrooms": 3,
                    "bathrooms": 2,
                    "source": "Property Finder",
                    "relevance_score": 0.92,
                },
            ),
            Document(
                page_content="Garden duplex in Mivida New Cairo",
                metadata={
                    "property_id": "NW-202",
                    "title": "Garden Duplex in Mivida",
                    "property_type": "Duplex",
                    "location": "New Cairo",
                    "price": 9_600_000.0,
                    "area_sqm": 240.0,
                    "bedrooms": 4,
                    "bathrooms": 3,
                    "source": "Nawy",
                    "url": "https://www.nawy.com/property/nw-202",
                    "relevance_score": 0.88,
                },
            ),
        ]

    monkeypatch.setattr(search_router, "retrieve_properties", _fake_retrieve)

    first = client.post(
        "/api/v1/search",
        json={"query": "apartment in New Cairo", "k": 5},
    )
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["cached"] is False
    assert first_body["total"] == 2
    assert len(retrieval_calls) == 1
    assert first_body["properties"][0]["property_id"] == "PF-101"
    assert first_body["properties"][0]["source_type"] == "csv"
    assert first_body["properties"][0]["price_per_sqm"] == 40_000.0
    assert first_body["properties"][1]["source_type"] == "website"
    assert first_body["properties"][1]["url"] == "https://www.nawy.com/property/nw-202"

    # Normalized query ("  APARTMENT IN NEW CAIRO ") should hit the same Redis cache key
    second = client.post(
        "/api/v1/search",
        json={"query": "  APARTMENT IN NEW CAIRO ", "k": 5},
    )
    assert second.status_code == 200
    second_body = second.json()
    assert second_body["cached"] is True
    assert second_body["total"] == 2
    assert second_body["properties"] == first_body["properties"]
    assert len(retrieval_calls) == 1

    # include_live=True bypasses cache
    live = client.post(
        "/api/v1/search",
        json={"query": "apartment in New Cairo", "k": 5, "include_live": True},
    )
    assert live.status_code == 200
    assert live.json()["cached"] is False
    assert len(retrieval_calls) == 2


def test_get_property_detail_200_and_404(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sample = Property(
        property_id="PF-555",
        title="Villa in Sheikh Zayed",
        property_type="Villa",
        location="Sheikh Zayed",
        price=15_000_000.0,
        area_sqm=300.0,
        bedrooms=4,
        bathrooms=4,
        source="Property Finder",
        source_type="csv",
    )
    monkeypatch.setattr(
        search_router,
        "get_property",
        lambda pid: sample if pid == "PF-555" else None,
    )

    found = client.get("/api/v1/properties/PF-555")
    assert found.status_code == 200
    assert found.json()["property_id"] == "PF-555"
    assert found.json()["price_per_sqm"] == 50_000.0

    not_found = client.get("/api/v1/properties/DOES-NOT-EXIST")
    assert not_found.status_code == 404

    blank_id = client.get("/api/v1/properties/%20%20")
    assert blank_id.status_code == 404


def test_market_stats_endpoint_and_cache(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_redis = FakeRedis()
    monkeypatch.setattr(redis_client, "get_redis_client", lambda: fake_redis)

    calls = 0
    expected = MarketStatsOut(
        total_properties=120,
        transaction_type="sale",
        price_period="one_time",
        avg_price=7_500_000.0,
        median_price=6_200_000.0,
        avg_price_per_sqm=42_000.0,
        median_price_per_sqm=40_000.0,
        sources={"Property Finder": 80, "Nawy": 40},
        property_types={"Apartment": 70, "Villa": 50},
        top_locations=[
            LocationStatsSummary(
                location="New Cairo",
                count=55,
                avg_price=6_800_000.0,
                median_price=6_000_000.0,
                avg_price_per_sqm=41_000.0,
                median_price_per_sqm=40_000.0,
            )
        ],
    )

    def _fake_market_stats(transaction_type: str = "sale") -> MarketStatsOut:
        nonlocal calls
        calls += 1
        assert transaction_type == "sale"
        return expected

    monkeypatch.setattr(stats_router, "get_market_stats", _fake_market_stats)

    first = client.get("/api/v1/stats")
    assert first.status_code == 200
    assert first.json()["total_properties"] == 120
    assert first.json()["top_locations"][0]["location"] == "New Cairo"
    assert calls == 1

    second = client.get("/api/v1/stats")
    assert second.status_code == 200
    assert second.json() == first.json()
    assert calls == 1


def test_location_price_stats_endpoint(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad = client.get("/api/v1/stats/price", params={"location": "a"})
    assert bad.status_code == 422

    blank = client.get("/api/v1/stats/price", params={"location": "   "})
    assert blank.status_code == 422

    captured: dict[str, Any] = {}

    def _fake_location_stats(
        location: str,
        property_type: str | None = None,
        transaction_type: str = "sale",
    ) -> LocationPriceStatsOut:
        captured["location"] = location
        captured["property_type"] = property_type
        captured["transaction_type"] = transaction_type
        return LocationPriceStatsOut(
            location=location,
            transaction_type=transaction_type,
            price_period="monthly" if transaction_type == "rent" else "one_time",
            property_type=property_type,
            count=12,
            min_price=3_500_000.0,
            max_price=9_000_000.0,
            avg_price=5_800_000.0,
            median_price=5_500_000.0,
            min_price_per_sqm=32_000.0,
            max_price_per_sqm=55_000.0,
            avg_price_per_sqm=41_000.0,
            median_price_per_sqm=40_000.0,
            p25_price_per_sqm=36_000.0,
            p75_price_per_sqm=45_000.0,
        )

    monkeypatch.setattr(stats_router, "get_location_price_stats", _fake_location_stats)

    resp = client.get(
        "/api/v1/stats/price",
        params={"location": "  New Cairo ", "property_type": " Apartment "},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert captured == {
        "location": "New Cairo",
        "property_type": "Apartment",
        "transaction_type": "sale",
    }
    assert body["count"] == 12
    assert body["median_price_per_sqm"] == 40_000.0
    assert body["p25_price_per_sqm"] == 36_000.0
    assert body["p75_price_per_sqm"] == 45_000.0


def test_evaluate_property_endpoint_and_validation(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invalid = client.post(
        "/api/v1/stats/evaluate",
        json={"location": "New Cairo", "area_sqm": 5, "asking_price": 5000},
    )
    assert invalid.status_code == 422

    comparables = [
        Property(
            property_id="NC-1",
            title="New Cairo Apartment 1",
            transaction_type="sale",
            price_period="one_time",
            property_type="Apartment",
            location="New Cairo",
            price=4_000_000.0,
            area_sqm=100.0,
            bedrooms=2,
            source="Property Finder",
        ),
        Property(
            property_id="NC-2",
            title="New Cairo Apartment 2",
            transaction_type="sale",
            price_period="one_time",
            property_type="Apartment",
            location="New Cairo",
            price=6_000_000.0,
            area_sqm=150.0,
            bedrooms=3,
            source="Property Finder",
        ),
        Property(
            property_id="NC-3",
            title="New Cairo Apartment 3",
            transaction_type="sale",
            price_period="one_time",
            property_type="Apartment",
            location="New Cairo",
            price=8_000_000.0,
            area_sqm=200.0,
            bedrooms=3,
            source="Property Finder",
        ),
    ]
    monkeypatch.setattr(
        retrieval_mod,
        "_load_all_indexed_properties",
        lambda limit=5000: comparables,
    )

    fair_resp = client.post(
        "/api/v1/stats/evaluate",
        json={
            "location": "New Cairo",
            "area_sqm": 150.0,
            "asking_price": 6_150_000.0,
            "property_type": "Apartment",
            "bedrooms": 3,
        },
    )
    assert fair_resp.status_code == 200
    fair_data = fair_resp.json()
    assert fair_data["verdict"] == "fair"
    assert fair_data["comparable_count"] == 3
    assert fair_data["market_median_price_per_sqm"] == 40_000.0
    assert fair_data["estimated_fair_price"] == 6_000_000.0
    assert fair_data["asking_price_per_sqm"] == 41_000.0
    assert len(fair_data["comparables"]) == 3

    high_resp = client.post(
        "/api/v1/stats/evaluate",
        json={
            "location": "New Cairo",
            "area_sqm": 150.0,
            "asking_price": 9_000_000.0,
            "property_type": "Apartment",
        },
    )
    assert high_resp.status_code == 200
    assert high_resp.json()["verdict"] == "above_market"
    assert high_resp.json()["deviation_percent"] == 50.0
