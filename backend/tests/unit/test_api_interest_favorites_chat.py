from __future__ import annotations

import json
import uuid
from collections.abc import Generator, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from sqlalchemy import create_engine, event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.agent import service as agent_service
from app.agent import tools as agent_tools
from app.api.v1 import favorites as favorites_router
from app.core import redis_client
from app.core.config import settings
from app.db.models import ChatMessage, ChatSession
from app.db.session import Base, get_db
from app.main import app
from app.rag import retrieval as retrieval_mod
from app.schemas.contract import ChatEvent, Property
from app.services import interest as interest_service


@pytest.fixture(autouse=True)
def isolated_api_env(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Isolate Redis, rate limits, LLM keys, and dependency overrides for every unit test."""
    redis_client._in_memory_windows.clear()
    redis_client._redis_client = None
    redis_client._last_failure_ts = 0.0
    monkeypatch.setattr(redis_client, "get_redis_client", lambda: None)
    monkeypatch.setattr(settings, "ENV", "dev")
    monkeypatch.setattr(settings, "JWT_SECRET", "test-secret-key-for-aqar-ai-unit-tests-0123456789")
    monkeypatch.setattr(settings, "RATE_LIMIT_AUTH_PER_MIN", 100)
    monkeypatch.setattr(settings, "RATE_LIMIT_CHAT_PER_MIN", 100)
    monkeypatch.setattr(settings, "LLM_API_KEY", "")
    monkeypatch.setattr(settings, "LANGFUSE_PUBLIC_KEY", "")
    monkeypatch.setattr(settings, "LANGFUSE_SECRET_KEY", "")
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


def _register_user(
    client: TestClient,
    *,
    email: str,
    password: str = "StrongPass123!",
    full_name: str = "Test Buyer",
    phone: str = "01012345678",
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "phone": phone,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _make_property(
    *,
    property_id: str = "PF-101",
    title: str = "Luxury Penthouse in Fifth Settlement",
    location: str = "Fifth Settlement, New Cairo",
    price: float = 10_000_000.0,
    area_sqm: float = 250.0,
    bedrooms: int = 4,
    bathrooms: int = 3,
    source: str = "Property Finder",
    url: str | None = "https://www.propertyfinder.eg/pf-101",
) -> Property:
    source_type = "website" if url else "csv"
    return Property(
        property_id=property_id,
        title=title,
        transaction_type="sale",
        price_period="one_time",
        property_type="Apartment",
        location=location,
        price=price,
        area_sqm=area_sqm,
        bedrooms=bedrooms,
        bathrooms=bathrooms,
        amenities=["Security", "Clubhouse"],
        url=url,
        source=source,
        source_type=source_type,
        source_file="../data/processed/property_documents.json" if source_type == "csv" else None,
        chunk_id=f"{property_id}::chunk_0",
    )


def _patch_get_property(
    monkeypatch: pytest.MonkeyPatch,
    catalog: dict[str, Property],
) -> None:
    def _lookup(pid: str) -> Property | None:
        return catalog.get((pid or "").strip())

    monkeypatch.setattr(retrieval_mod, "get_property", _lookup)
    monkeypatch.setattr(interest_service, "get_property", _lookup)
    monkeypatch.setattr(favorites_router, "get_property", _lookup)


def _parse_sse_frames(body: str) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    for line in body.splitlines():
        if line.startswith("data:"):
            raw = line[len("data:") :].strip()
            if raw:
                frames.append(json.loads(raw))
    return frames


@pytest.mark.parametrize("endpoint", ["/api/v1/interests", "/api/v1/interest"])
def test_interest_rejects_invalid_mobile_and_unknown_property(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
) -> None:
    _patch_get_property(monkeypatch, {"PF-101": _make_property(property_id="PF-101")})

    short_mobile = client.post(
        endpoint,
        json={
            "property_id": "PF-101",
            "buyer_name": "Youssef Adel",
            "buyer_phone": "12345",
        },
    )
    assert short_mobile.status_code == 422

    non_egyptian_mobile = client.post(
        endpoint,
        json={
            "property_id": "PF-101",
            "buyer_name": "Youssef Adel",
            "buyer_phone": "02123456789",
        },
    )
    assert non_egyptian_mobile.status_code == 422
    assert "egyptian mobile" in non_egyptian_mobile.json()["detail"].lower()

    unknown_prop = client.post(
        endpoint,
        json={
            "property_id": "UNKNOWN-999",
            "buyer_name": "Youssef Adel",
            "buyer_phone": "01012345678",
        },
    )
    assert unknown_prop.status_code == 422
    assert "not found" in unknown_prop.json()["detail"].lower()


@pytest.mark.parametrize("endpoint", ["/api/v1/interests", "/api/v1/interest"])
def test_interest_overrides_forged_client_metadata_with_real_property(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
) -> None:
    real_prop = _make_property(
        property_id="PF-101",
        title="Authoritative Palm Hills Villa",
        location="Sheikh Zayed",
        price=10_000_000.0,
        source="Property Finder",
        url="https://www.propertyfinder.eg/pf-101",
    )
    _patch_get_property(monkeypatch, {"PF-101": real_prop})

    user = _register_user(client, email="buyer1@example.com")
    resp = client.post(
        endpoint,
        headers=_auth_headers(user["access_token"]),
        json={
            "property_id": "PF-101",
            "property_title": "Forged 1 EGP Penthouse",
            "location": "Fake City",
            "price_egp": 1.0,
            "source": "SpoofedSource",
            "source_type": "csv",
            "listing_url": "https://evil.example.com/phish",
            "source_file": "/etc/passwd",
            "chunk_id": "forged::chunk",
            "buyer_name": "  Nourhan Tarek  ",
            "buyer_phone": "+20 10-1234-5678",
            "buyer_email": "NOURHAN@EXAMPLE.COM",
            "notes": "  Prefer weekend viewing  ",
            "payment_plan": "8 years",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["user_id"] == user["user"]["id"]
    assert body["property_id"] == "PF-101"
    assert body["property_title"] == "Authoritative Palm Hills Villa"
    assert body["location"] == "Sheikh Zayed"
    assert body["price_egp"] == 10_000_000.0
    assert body["source"] == "Property Finder"
    assert body["source_type"] == "website"
    assert body["listing_url"] == "https://www.propertyfinder.eg/pf-101"
    assert body["chunk_id"] == "PF-101::chunk_0"
    assert body["buyer_name"] == "Nourhan Tarek"
    assert body["buyer_phone"] == "+201012345678"
    assert body["buyer_email"] == "nourhan@example.com"
    assert body["notes"] == "Prefer weekend viewing"
    assert body["down_payment_egp"] == 1_000_000.0
    assert body["estimated_monthly_egp"] == 93_750.0
    assert body["status"] == "pending"


def test_interest_submissions_are_rate_limited_for_anonymous_visitors(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_get_property(monkeypatch, {"PF-101": _make_property(property_id="PF-101")})
    monkeypatch.setattr(settings, "RATE_LIMIT_INTEREST_PER_MIN", 1)

    payload = {
        "property_id": "PF-101",
        "buyer_name": "Anonymous Buyer",
        "buyer_phone": "01012345678",
    }
    first = client.post("/api/v1/interests", json=payload)
    assert first.status_code == 201, first.text

    limited = client.post("/api/v1/interest", json=payload)
    assert limited.status_code == 429
    assert "too many" in limited.json()["detail"].lower()


def test_interest_submissions_are_rate_limited_per_authenticated_user(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_get_property(monkeypatch, {"PF-101": _make_property(property_id="PF-101")})
    monkeypatch.setattr(settings, "RATE_LIMIT_INTEREST_PER_MIN", 2)
    user = _register_user(client, email="interest-limited@example.com")
    headers = _auth_headers(user["access_token"])
    payload = {
        "property_id": "PF-101",
        "buyer_name": "Registered Buyer",
        "buyer_phone": "01012345678",
    }

    for source_ip in ("203.0.113.1", "203.0.113.2"):
        response = client.post(
            "/api/v1/interests",
            headers={**headers, "X-Real-IP": source_ip},
            json=payload,
        )
        assert response.status_code == 201, response.text

    limited = client.post(
        "/api/v1/interests",
        headers={**headers, "X-Real-IP": "203.0.113.3"},
        json=payload,
    )
    assert limited.status_code == 429


def test_contact_data_suppresses_langfuse_for_current_and_past_session_turns(
    db_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    callbacks: list[dict[str, Any]] = []

    def _fake_callback(**kwargs: Any) -> object:
        callbacks.append(kwargs)
        return object()

    monkeypatch.setattr(agent_service, "get_langfuse_callback", _fake_callback)
    with db_session_factory() as db:
        db.add(ChatSession(id="sess_pii_history", user_id=None))
        db.add(
            ChatMessage(
                session_id="sess_pii_history",
                role="user",
                content="You can reach me at 010 1234 5678 or buyer@example.com",
                tool_calls_json=[],
            )
        )
        db.commit()

        current_pii = agent_service._build_run_config(
            "sess_current_pii",
            None,
            "general",
            db=db,
            user_message="My number is +20 10-1234-5678",
        )
        lead_request = agent_service._build_run_config(
            "sess_lead",
            None,
            "register_interest",
            db=db,
            user_message="Please register my interest in PF-101",
        )
        old_pii = agent_service._build_run_config(
            "sess_pii_history",
            None,
            "general",
            db=db,
            user_message="Find a flat in Maadi",
        )
        safe = agent_service._build_run_config(
            "sess_safe",
            None,
            "search",
            db=db,
            user_message="Find a flat in Maadi",
        )

    assert "callbacks" not in current_pii
    assert "callbacks" not in lead_request
    assert "callbacks" not in old_pii
    assert len(safe["callbacks"]) == 1
    assert len(callbacks) == 1


def test_chat_session_database_error_fails_closed_before_agent_invocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class UnavailableDatabase:
        def get(self, *_args: Any, **_kwargs: Any) -> None:
            raise SQLAlchemyError("database unavailable")

    agent_invoked = False

    def _agent_must_not_run() -> object:
        nonlocal agent_invoked
        agent_invoked = True
        raise AssertionError("agent must not run before session ownership is verified")

    monkeypatch.setattr(agent_service, "_has_configured_llm_or_mock", lambda: True)
    monkeypatch.setattr(agent_service, "_resolve_agent", _agent_must_not_run)

    with pytest.raises(SQLAlchemyError, match="database unavailable"):
        agent_service.run_chat(
            "Find an apartment",
            "sess_private_unknown",
            user_id=str(uuid.uuid4()),
            db=UnavailableDatabase(),  # type: ignore[arg-type]
        )
    assert not agent_invoked


def test_interest_list_patch_delete_enforce_ownership(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_get_property(
        monkeypatch,
        {
            "PF-101": _make_property(property_id="PF-101", title="Unit A", price=4_000_000.0),
            "PF-102": _make_property(property_id="PF-102", title="Unit B", price=6_000_000.0),
        },
    )

    random_id = uuid.uuid4()
    assert client.get("/api/v1/interests").status_code == 401
    assert client.patch(f"/api/v1/interests/{random_id}", json={"status": "scheduled"}).status_code == 401
    assert client.delete(f"/api/v1/interests/{random_id}").status_code == 401

    owner = _register_user(client, email="owner@example.com")
    other = _register_user(client, email="other@example.com")
    owner_headers = _auth_headers(owner["access_token"])
    other_headers = _auth_headers(other["access_token"])

    first = client.post(
        "/api/v1/interests",
        headers=owner_headers,
        json={"property_id": "PF-101", "buyer_name": "Owner Buyer", "buyer_phone": "01011112222"},
    )
    assert first.status_code == 201
    second = client.post(
        "/api/v1/interests",
        headers=owner_headers,
        json={"property_id": "PF-102", "buyer_name": "Owner Buyer", "buyer_phone": "01011112222"},
    )
    assert second.status_code == 201
    other_interest = client.post(
        "/api/v1/interests",
        headers=other_headers,
        json={"property_id": "PF-101", "buyer_name": "Other Buyer", "buyer_phone": "01233334444"},
    )
    assert other_interest.status_code == 201

    owner_list = client.get("/api/v1/interests", headers=owner_headers)
    assert owner_list.status_code == 200
    owner_items = owner_list.json()
    assert len(owner_items) == 2
    assert {item["property_id"] for item in owner_items} == {"PF-101", "PF-102"}

    target_id = first.json()["id"]

    # Another user cannot view/update/delete owner's interest
    forbidden_patch = client.patch(
        f"/api/v1/interests/{target_id}",
        headers=other_headers,
        json={"status": "scheduled", "notes": "Hijacked"},
    )
    assert forbidden_patch.status_code == 404

    forbidden_delete = client.delete(f"/api/v1/interests/{target_id}", headers=other_headers)
    assert forbidden_delete.status_code == 404

    # Owner can update status & notes
    invalid_status = client.patch(
        f"/api/v1/interests/{target_id}",
        headers=owner_headers,
        json={"status": "invalid_state"},
    )
    assert invalid_status.status_code == 422

    patched = client.patch(
        f"/api/v1/interests/{target_id}",
        headers=owner_headers,
        json={"status": "scheduled", "notes": "  Viewing on Friday at 4 PM  "},
    )
    assert patched.status_code == 200
    assert patched.json()["status"] == "scheduled"
    assert patched.json()["notes"] == "Viewing on Friday at 4 PM"

    # Owner can delete own interest; second delete returns 404
    deleted = client.delete(f"/api/v1/interests/{target_id}", headers=owner_headers)
    assert deleted.status_code == 204

    after_delete = client.get("/api/v1/interests", headers=owner_headers)
    assert after_delete.status_code == 200
    assert [item["id"] for item in after_delete.json()] == [second.json()["id"]]

    assert client.delete(f"/api/v1/interests/{target_id}", headers=owner_headers).status_code == 404


def test_favorites_require_auth(client: TestClient) -> None:
    assert client.get("/api/v1/favorites").status_code == 401
    assert client.post("/api/v1/favorites", json={"property_id": "PF-101"}).status_code == 401
    assert client.delete("/api/v1/favorites/PF-101").status_code == 401


def test_favorites_add_update_list_delete_and_404_unknown(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog: dict[str, Property] = {
        "PF-101": _make_property(
            property_id="PF-101", title="Canonical Fifth Settlement Apt", price=6_000_000.0
        ),
        "NW-202": _make_property(
            property_id="NW-202", title="Mivida Duplex", price=9_500_000.0, source="Nawy"
        ),
    }
    _patch_get_property(monkeypatch, catalog)

    user_a = _register_user(client, email="fav_a@example.com")
    user_b = _register_user(client, email="fav_b@example.com")
    headers_a = _auth_headers(user_a["access_token"])
    headers_b = _auth_headers(user_b["access_token"])

    # Unknown property without snapshot -> 404
    missing = client.post("/api/v1/favorites", headers=headers_a, json={"property_id": "UNKNOWN-404"})
    assert missing.status_code == 404

    # Authoritative RAG lookup overrides client snapshot
    added = client.post(
        "/api/v1/favorites",
        headers=headers_a,
        json={
            "property_id": "PF-101",
            "property_data": {
                "property_id": "PF-101",
                "title": "Forged Client Title",
                "price": 1.0,
            },
        },
    )
    assert added.status_code == 201
    added_body = added.json()
    assert added_body["property_id"] == "PF-101"
    assert added_body["property_data"]["title"] == "Canonical Fifth Settlement Apt"
    assert added_body["property_data"]["price"] == 6_000_000.0

    # Updating an existing favorite overwrites snapshot in place without duplicating
    catalog["PF-101"] = _make_property(
        property_id="PF-101",
        title="Canonical Fifth Settlement Apt (Updated)",
        price=6_500_000.0,
    )
    updated = client.post("/api/v1/favorites", headers=headers_a, json={"property_id": "PF-101"})
    assert updated.status_code == 201
    assert updated.json()["id"] == added_body["id"]
    assert updated.json()["property_data"]["title"] == "Canonical Fifth Settlement Apt (Updated)"
    assert updated.json()["property_data"]["price"] == 6_500_000.0

    # Add a second favorite
    second = client.post("/api/v1/favorites", headers=headers_a, json={"property_id": "NW-202"})
    assert second.status_code == 201

    list_a = client.get("/api/v1/favorites", headers=headers_a)
    assert list_a.status_code == 200
    items_a = list_a.json()
    assert len(items_a) == 2
    assert {item["property_id"] for item in items_a} == {"PF-101", "NW-202"}

    # User B sees only their own favorites and cannot delete User A's favorite
    assert client.get("/api/v1/favorites", headers=headers_b).json() == []
    assert client.delete("/api/v1/favorites/PF-101", headers=headers_b).status_code == 404

    # User A deletes PF-101; second delete returns 404
    deleted = client.delete("/api/v1/favorites/PF-101", headers=headers_a)
    assert deleted.status_code == 204
    remaining = client.get("/api/v1/favorites", headers=headers_a).json()
    assert [item["property_id"] for item in remaining] == ["NW-202"]
    assert client.delete("/api/v1/favorites/PF-101", headers=headers_a).status_code == 404


def test_chat_and_stream_parse_sse_frames(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prop = _make_property(property_id="PF-101", title="New Cairo Smart Apartment", price=5_500_000.0)
    prop_payload = prop.model_dump(mode="json")

    class FakeAgent:
        def invoke(self, _state: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
            return {
                "intent": "search",
                "messages": [
                    AIMessage(
                        content="Here is a matching apartment in New Cairo.",
                    )
                ],
                "turn_properties": [prop_payload],
                "tool_calls": [{"name": "search_properties", "args": {"query": "New Cairo"}}],
                "grounding_warnings": [],
            }

        def stream(
            self,
            _state: dict[str, Any],
            config: dict[str, Any] | None = None,
            stream_mode: list[str] | None = None,
        ) -> Iterator[tuple[str, Any]]:
            yield ("updates", {"guardrail_input": {"intent": "search", "guardrail_blocked": False}})
            yield (
                "updates",
                {
                    "agent_model": {
                        "messages": [
                            AIMessage(
                                content="",
                                tool_calls=[
                                    {
                                        "name": "search_properties",
                                        "args": {"query": "New Cairo"},
                                        "id": "call_1",
                                    }
                                ],
                            )
                        ]
                    }
                },
            )
            yield (
                "updates",
                {
                    "tools": {
                        "messages": [
                            ToolMessage(
                                content=json.dumps({"count": 1, "results": [prop_payload]}),
                                name="search_properties",
                                tool_call_id="call_1",
                            )
                        ]
                    }
                },
            )
            yield ("messages", (AIMessageChunk(content="Found "), {"langgraph_node": "agent_model"}))
            yield ("messages", (AIMessageChunk(content="1 unit."), {"langgraph_node": "agent_model"}))
            yield ("updates", {"agent_model": {"messages": [AIMessage(content="Found 1 unit.")]}})
            yield (
                "updates",
                {
                    "guardrail_output": {
                        "turn_properties": [prop_payload],
                        "grounding_warnings": [],
                        "messages": [AIMessage(content="Found 1 unit.")],
                    }
                },
            )

    monkeypatch.setattr(agent_service, "get_agent", lambda: FakeAgent())

    user = _register_user(client, email="chatuser@example.com")
    headers = _auth_headers(user["access_token"])

    sync_resp = client.post(
        "/api/v1/chat",
        headers=headers,
        json={"message": "Find an apartment in New Cairo", "session_id": "sess_sync_101"},
    )
    assert sync_resp.status_code == 200, sync_resp.text
    sync_body = sync_resp.json()
    assert sync_body["session_id"] == "sess_sync_101"
    assert sync_body["answer"] == "Here is a matching apartment in New Cairo."
    assert len(sync_body["properties"]) == 1
    assert sync_body["properties"][0]["property_id"] == "PF-101"
    assert sync_body["tool_calls"][0]["name"] == "search_properties"

    stream_resp = client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={"message": "Stream apartments in New Cairo", "session_id": "sess_stream_101"},
    )
    assert stream_resp.status_code == 200
    assert "text/event-stream" in stream_resp.headers["content-type"]

    frames = _parse_sse_frames(stream_resp.text)
    validated = [ChatEvent.model_validate(frame) for frame in frames]
    frame_types = [ev.type for ev in validated]

    assert "tool" in frame_types
    assert "token" in frame_types
    assert "properties" in frame_types
    assert frame_types[-1] == "done"

    tool_events = [ev.data for ev in validated if ev.type == "tool"]
    assert {"name": "search_properties", "status": "started"} in tool_events
    assert {"name": "search_properties", "status": "completed"} in tool_events

    token_text = "".join(ev.data for ev in validated if ev.type == "token")
    assert token_text == "Found 1 unit."

    prop_events = [ev.data for ev in validated if ev.type == "properties"]
    assert len(prop_events) == 1
    assert prop_events[0][0]["property_id"] == "PF-101"

    done_events = [ev.data for ev in validated if ev.type == "done"]
    assert done_events == [{"session_id": "sess_stream_101"}]


def test_chat_stream_fallback_emits_sse_frames_without_llm(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        agent_tools,
        "retrieve_properties",
        lambda **_kwargs: [
            Document(
                page_content="Apartment in Fifth Settlement New Cairo",
                metadata={
                    "property_id": "PF-303",
                    "title": "Fallback Apartment in New Cairo",
                    "property_type": "Apartment",
                    "location": "New Cairo",
                    "price": 5_000_000.0,
                    "area_sqm": 140.0,
                    "bedrooms": 3,
                    "source": "Property Finder",
                },
            )
        ],
    )

    resp = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "Apartment in New Cairo under 6 million",
            "session_id": "sess_fb_stream",
            "session_token": "b" * 64,
        },
    )
    assert resp.status_code == 200
    frames = [ChatEvent.model_validate(frame) for frame in _parse_sse_frames(resp.text)]
    assert [f.type for f in frames] == ["tool", "tool", "token", "properties", "done"]
    assert frames[0].data == {"name": "search_properties", "status": "started"}
    assert frames[1].data == {"name": "search_properties", "status": "completed"}
    assert "Fallback Apartment in New Cairo" in frames[2].data
    assert frames[3].data[0]["property_id"] == "PF-303"
    assert frames[4].data == {"session_id": "sess_fb_stream"}


def test_chat_and_sessions_enforce_ownership_across_users(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class EchoAgent:
        def invoke(self, state: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
            return {
                "intent": "general",
                "messages": [AIMessage(content="Welcome to Aqar-AI.")],
                "turn_properties": [],
                "tool_calls": [],
                "grounding_warnings": [],
            }

        def stream(
            self,
            state: dict[str, Any],
            config: dict[str, Any] | None = None,
            stream_mode: list[str] | None = None,
        ) -> Iterator[tuple[str, Any]]:
            yield (
                "messages",
                (AIMessageChunk(content="Welcome to Aqar-AI."), {"langgraph_node": "agent_model"}),
            )
            yield (
                "updates",
                {
                    "guardrail_output": {
                        "turn_properties": [],
                        "grounding_warnings": [],
                        "messages": [AIMessage(content="Welcome to Aqar-AI.")],
                    }
                },
            )

    monkeypatch.setattr(agent_service, "get_agent", lambda: EchoAgent())

    user_a = _register_user(client, email="sess_owner@example.com")
    user_b = _register_user(client, email="sess_intruder@example.com")
    headers_a = _auth_headers(user_a["access_token"])
    headers_b = _auth_headers(user_b["access_token"])

    # Anonymous sessions remain anonymous; logging in does not transfer their history.
    guest_session = client.post(
        "/api/v1/chat",
        json={
            "message": "Guest conversation",
            "session_id": "sess_guest_owner",
            "session_token": "c" * 64,
        },
    )
    assert guest_session.status_code == 200
    guest_claim = client.post(
        "/api/v1/chat",
        headers=headers_a,
        json={"message": "Claim guest history", "session_id": "sess_guest_owner"},
    )
    assert guest_claim.status_code == 403

    # Create session owned by User A
    create_resp = client.post(
        "/api/v1/chat",
        headers=headers_a,
        json={"message": "Hello Aqar-AI", "session_id": "sess_private_a"},
    )
    assert create_resp.status_code == 200

    # User B and anonymous callers receive 403 when writing to User A's session
    for actor_headers in (headers_b, {}):
        write_sync = client.post(
            "/api/v1/chat",
            headers=actor_headers,
            json={"message": "Hijack attempt", "session_id": "sess_private_a"},
        )
        assert write_sync.status_code == 403

        write_stream = client.post(
            "/api/v1/chat/stream",
            headers=actor_headers,
            json={"message": "Hijack stream attempt", "session_id": "sess_private_a"},
        )
        assert write_stream.status_code == 403

    # Unauthenticated session reads/deletes return 401
    assert client.get("/api/v1/sessions").status_code == 401
    assert client.get("/api/v1/chat/sessions").status_code == 401
    assert client.get("/api/v1/sessions/sess_private_a").status_code == 401
    assert client.get("/api/v1/chat/sessions/sess_private_a").status_code == 401
    assert client.delete("/api/v1/sessions/sess_private_a").status_code == 401
    assert client.delete("/api/v1/chat/sessions/sess_private_a").status_code == 401

    # User B receives empty list and 404 on both primary and alias session endpoints
    assert client.get("/api/v1/sessions", headers=headers_b).json() == []
    assert client.get("/api/v1/chat/sessions", headers=headers_b).json() == []
    assert client.get("/api/v1/sessions/sess_private_a", headers=headers_b).status_code == 404
    assert client.get("/api/v1/chat/sessions/sess_private_a", headers=headers_b).status_code == 404
    assert client.delete("/api/v1/sessions/sess_private_a", headers=headers_b).status_code == 404
    assert client.delete("/api/v1/chat/sessions/sess_private_a", headers=headers_b).status_code == 404

    # User A sees session metadata and ordered message history on both routes
    list_a = client.get("/api/v1/sessions", headers=headers_a)
    assert list_a.status_code == 200
    assert len(list_a.json()) == 1
    assert list_a.json()[0]["id"] == "sess_private_a"
    assert list_a.json()[0]["message_count"] == 2

    detail_primary = client.get("/api/v1/sessions/sess_private_a", headers=headers_a)
    detail_alias = client.get("/api/v1/chat/sessions/sess_private_a", headers=headers_a)
    assert detail_primary.status_code == 200
    assert detail_alias.status_code == 200
    assert detail_primary.json() == detail_alias.json()
    msgs = detail_primary.json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[0]["content"] == "Hello Aqar-AI"
    assert msgs[1]["content"] == "Welcome to Aqar-AI."

    # User A deletes via primary route; both routes now return 404
    del_resp = client.delete("/api/v1/sessions/sess_private_a", headers=headers_a)
    assert del_resp.status_code == 204
    assert client.get("/api/v1/sessions/sess_private_a", headers=headers_a).status_code == 404
    assert client.get("/api/v1/chat/sessions/sess_private_a", headers=headers_a).status_code == 404

    # User A creates another session via stream and deletes via /chat/sessions/{id} alias
    stream_ok = client.post(
        "/api/v1/chat/stream",
        headers=headers_a,
        json={"message": "Second session", "session_id": "sess_private_a2"},
    )
    assert stream_ok.status_code == 200
    del_alias = client.delete("/api/v1/chat/sessions/sess_private_a2", headers=headers_a)
    assert del_alias.status_code == 204
    assert client.get("/api/v1/sessions/sess_private_a2", headers=headers_a).status_code == 404
