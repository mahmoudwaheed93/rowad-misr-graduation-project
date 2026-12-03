from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, text

from app.core import redis_client
from app.core.config import settings
from app.db.models import ChatMessage, ChatSession, Favorite, Interest, User
from app.db.session import Base, SessionLocal
from app.db.session import engine as db_engine
from app.main import app
from app.schemas.contract import Property
from app.services import interest as interest_service

pytestmark = pytest.mark.integration


def _ensure_configured_db_available() -> None:
    """Verify configured DATABASE_URL is reachable (skipping cleanly when offline)."""
    url = settings.DATABASE_URL
    connect_args: dict[str, Any] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    elif url.startswith("postgresql"):
        connect_args["connect_timeout"] = 3

    probe_engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True)
    try:
        with probe_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Configured DATABASE_URL ({url}) is unavailable: {exc}")
    finally:
        probe_engine.dispose()

    Base.metadata.create_all(bind=db_engine)


@pytest.mark.integration
def test_full_auth_favorites_interest_sessions_flow_against_configured_db(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise register -> login -> me -> favorites -> interest -> sessions against DATABASE_URL."""
    _ensure_configured_db_available()

    redis_client._in_memory_windows.clear()
    redis_client._redis_client = None
    redis_client._last_failure_ts = 0.0
    monkeypatch.setattr(redis_client, "get_redis_client", lambda: None)
    monkeypatch.setattr(settings, "RATE_LIMIT_AUTH_PER_MIN", 100)
    monkeypatch.setattr(settings, "RATE_LIMIT_CHAT_PER_MIN", 100)
    monkeypatch.setattr(settings, "LLM_API_KEY", "")
    monkeypatch.setattr(settings, "LANGFUSE_PUBLIC_KEY", "")
    monkeypatch.setattr(settings, "LANGFUSE_SECRET_KEY", "")

    suffix = uuid.uuid4().hex[:10]
    test_email = f"int_{suffix}@example.com"
    test_password = "IntegrationPass#2026"
    test_property_id = f"INT-{suffix}"
    test_session_id = f"sess_int_{suffix}"

    sample_prop = Property(
        property_id=test_property_id,
        title="Integration Villa in New Cairo",
        property_type="Villa",
        location="New Cairo",
        price=12_000_000.0,
        area_sqm=320.0,
        bedrooms=4,
        bathrooms=4,
        amenities=["Garden", "Security"],
        source="Property Finder",
        source_type="csv",
        source_file="../data/processed/property_documents.json",
        chunk_id=f"{test_property_id}::chunk_0",
    )

    orig_get_property = interest_service.get_property
    monkeypatch.setattr(
        interest_service,
        "get_property",
        lambda pid: sample_prop if (pid or "").strip() == test_property_id else orig_get_property(pid),
    )

    created_user_id: uuid.UUID | None = None
    try:
        with TestClient(app) as client:
            # 1. Register
            reg_resp = client.post(
                "/api/v1/auth/register",
                json={
                    "email": test_email,
                    "password": test_password,
                    "full_name": "Integration Buyer",
                    "phone": "01098765432",
                },
            )
            assert reg_resp.status_code == 201, reg_resp.text
            reg_body = reg_resp.json()
            assert reg_body["token_type"] == "bearer"
            assert reg_body["user"]["email"] == test_email
            created_user_id = uuid.UUID(reg_body["user"]["id"])

            # 2. Login
            login_resp = client.post(
                "/api/v1/auth/login",
                json={"email": test_email, "password": test_password},
            )
            assert login_resp.status_code == 200, login_resp.text
            token = login_resp.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            # 3. Me
            me_resp = client.get("/api/v1/auth/me", headers=headers)
            assert me_resp.status_code == 200, me_resp.text
            assert me_resp.json()["id"] == str(created_user_id)
            assert me_resp.json()["email"] == test_email

            # 4. Favorites (create -> list)
            fav_create = client.post(
                "/api/v1/favorites",
                headers=headers,
                json={
                    "property_id": test_property_id,
                    "property_data": sample_prop.model_dump(mode="json"),
                },
            )
            assert fav_create.status_code == 201, fav_create.text
            assert fav_create.json()["property_id"] == test_property_id

            fav_list = client.get("/api/v1/favorites", headers=headers)
            assert fav_list.status_code == 200
            assert [item["property_id"] for item in fav_list.json()] == [test_property_id]

            # 5. Interest (create -> list -> patch)
            interest_create = client.post(
                "/api/v1/interests",
                headers=headers,
                json={
                    "property_id": test_property_id,
                    "buyer_name": "Integration Buyer",
                    "buyer_phone": "01098765432",
                    "notes": "DB persistence test",
                    "session_id": test_session_id,
                },
            )
            assert interest_create.status_code == 201, interest_create.text
            interest_data = interest_create.json()
            interest_id = interest_data["id"]
            assert interest_data["property_title"] == sample_prop.title
            assert interest_data["price_egp"] == sample_prop.price

            interest_list = client.get("/api/v1/interests", headers=headers)
            assert interest_list.status_code == 200
            assert [item["id"] for item in interest_list.json()] == [interest_id]

            interest_patch = client.patch(
                f"/api/v1/interests/{interest_id}",
                headers=headers,
                json={"status": "contacted"},
            )
            assert interest_patch.status_code == 200
            assert interest_patch.json()["status"] == "contacted"

            # 6. Chat & Sessions (chat -> list -> detail)
            chat_resp = client.post(
                "/api/v1/chat",
                headers=headers,
                json={"message": "Hello Aqar-AI", "session_id": test_session_id},
            )
            assert chat_resp.status_code == 200, chat_resp.text
            assert chat_resp.json()["session_id"] == test_session_id

            sessions_list = client.get("/api/v1/sessions", headers=headers)
            assert sessions_list.status_code == 200
            assert any(item["id"] == test_session_id for item in sessions_list.json())

            session_detail = client.get(f"/api/v1/sessions/{test_session_id}", headers=headers)
            assert session_detail.status_code == 200
            detail_body = session_detail.json()
            assert detail_body["id"] == test_session_id
            assert detail_body["message_count"] == 2
            assert [msg["role"] for msg in detail_body["messages"]] == ["user", "assistant"]

            # Verify rows directly in the configured database
            with SessionLocal() as db:
                db_user = db.scalar(select(User).where(User.id == created_user_id))
                db_fav = db.scalar(
                    select(Favorite).where(
                        Favorite.user_id == created_user_id,
                        Favorite.property_id == test_property_id,
                    )
                )
                db_interest = db.scalar(select(Interest).where(Interest.id == uuid.UUID(interest_id)))
                db_session = db.scalar(select(ChatSession).where(ChatSession.id == test_session_id))
                db_msgs = db.scalars(
                    select(ChatMessage).where(ChatMessage.session_id == test_session_id)
                ).all()
                assert db_user is not None
                assert db_fav is not None
                assert db_interest is not None
                assert db_session is not None and db_session.user_id == created_user_id
                assert len(db_msgs) == 2

            # Clean deletions through API
            assert client.delete(f"/api/v1/sessions/{test_session_id}", headers=headers).status_code == 204
            assert client.get(f"/api/v1/sessions/{test_session_id}", headers=headers).status_code == 404
            assert client.delete(f"/api/v1/interests/{interest_id}", headers=headers).status_code == 204
            assert client.delete(f"/api/v1/favorites/{test_property_id}", headers=headers).status_code == 204
    finally:
        redis_client._in_memory_windows.clear()
        with SessionLocal() as cleanup_db:
            cleanup_db.execute(delete(ChatMessage).where(ChatMessage.session_id == test_session_id))
            cleanup_db.execute(delete(ChatSession).where(ChatSession.id == test_session_id))
            cleanup_db.execute(delete(Interest).where(Interest.property_id == test_property_id))
            if created_user_id is not None:
                cleanup_db.execute(delete(Favorite).where(Favorite.user_id == created_user_id))
                cleanup_db.execute(delete(User).where(User.id == created_user_id))
            else:
                cleanup_db.execute(delete(User).where(User.email == test_email))
            cleanup_db.commit()
