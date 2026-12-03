from __future__ import annotations

from collections.abc import Generator
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from jwt import InvalidTokenError
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import chat as chat_router
from app.core import redis_client
from app.core.config import settings
from app.core.security import (
    JWT_ALGORITHM,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.db.models import User
from app.db.session import Base, get_db
from app.main import app


@pytest.fixture(autouse=True)
def isolated_security_env(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Keep Redis state, rate limits, and JWT/ENV settings deterministic per test."""
    redis_client._in_memory_windows.clear()
    redis_client._redis_client = None
    redis_client._last_failure_ts = 0.0
    monkeypatch.setattr(redis_client, "get_redis_client", lambda: None)
    monkeypatch.setattr(settings, "ENV", "dev")
    monkeypatch.setattr(settings, "JWT_SECRET", "test-secret-key-for-aqar-ai-unit-tests-0123456789")
    monkeypatch.setattr(settings, "RATE_LIMIT_AUTH_PER_MIN", 20)
    monkeypatch.setattr(settings, "RATE_LIMIT_CHAT_PER_MIN", 30)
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
    email: str = "buyer@aqar.test",
    password: str = "StrongPass123!",
    full_name: str = "Omar Khaled",
    phone: str | None = "01012345678",
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "email": email,
        "password": password,
        "full_name": full_name,
    }
    if phone is not None:
        payload["phone"] = phone
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_register_success_returns_201_token_and_user(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Alice.Hassan@Example.COM",
            "password": "SecurePassword#2026",
            "full_name": "  Alice Hassan  ",
            "phone": " 01012345678 ",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == settings.JWT_EXPIRE_MIN * 60
    assert isinstance(data["access_token"], str) and len(data["access_token"]) > 20

    user = data["user"]
    assert user["email"] == "alice.hassan@example.com"
    assert user["full_name"] == "Alice Hassan"
    assert user["phone"] == "01012345678"
    assert user["is_active"] is True
    assert "password" not in user
    assert "password_hash" not in user

    claims = decode_token(data["access_token"])
    assert claims["sub"] == user["id"]
    assert claims["type"] == "access"


def test_register_duplicate_email_returns_409(client: TestClient) -> None:
    _register_user(client, email="dup@example.com")
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "DUP@example.com",
            "password": "AnotherPassword123",
            "full_name": "Second User",
        },
    )
    assert resp.status_code == 409
    assert "already exists" in resp.json()["detail"].lower()


def test_register_weak_password_and_invalid_fields_return_422(client: TestClient) -> None:
    weak_pw = client.post(
        "/api/v1/auth/register",
        json={
            "email": "weak@example.com",
            "password": "short",
            "full_name": "Valid Name",
        },
    )
    assert weak_pw.status_code == 422

    blank_name = client.post(
        "/api/v1/auth/register",
        json={
            "email": "blankname@example.com",
            "password": "ValidPassword123",
            "full_name": "   ",
        },
    )
    assert blank_name.status_code == 422


def test_login_success_and_wrong_password_returns_401(client: TestClient) -> None:
    reg = _register_user(client, email="loginuser@example.com", password="CorrectPass#99")

    ok = client.post(
        "/api/v1/auth/login",
        json={"email": "LOGINUSER@example.com", "password": "CorrectPass#99"},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["access_token"]
    assert body["token_type"] == "bearer"
    assert body["user"]["id"] == reg["user"]["id"]

    wrong_pw = client.post(
        "/api/v1/auth/login",
        json={"email": "loginuser@example.com", "password": "WrongPassword!"},
    )
    assert wrong_pw.status_code == 401
    assert wrong_pw.headers.get("www-authenticate") == "Bearer"

    unknown = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "CorrectPass#99"},
    )
    assert unknown.status_code == 401


def test_login_inactive_user_returns_401(
    client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    _register_user(client, email="inactive@example.com", password="ValidPassword123")
    with db_session_factory() as db:
        user = db.query(User).filter(User.email == "inactive@example.com").one()
        user.is_active = False
        db.commit()

    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@example.com", "password": "ValidPassword123"},
    )
    assert resp.status_code == 401
    assert "inactive" in resp.json()["detail"].lower()


def test_auth_me_with_valid_missing_and_invalid_bearer(
    client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    missing = client.get("/api/v1/auth/me")
    assert missing.status_code == 401

    invalid = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not.a.valid.jwt"},
    )
    assert invalid.status_code == 401

    reg = _register_user(client, email="me@example.com")
    token = reg["access_token"]

    ok = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert ok.status_code == 200
    me_data = ok.json()
    assert me_data["id"] == reg["user"]["id"]
    assert me_data["email"] == "me@example.com"

    with db_session_factory() as db:
        user = db.query(User).filter(User.email == "me@example.com").one()
        user.is_active = False
        db.commit()

    inactive_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert inactive_resp.status_code == 401


def test_argon2_hash_and_verify() -> None:
    hashed = hash_password("CairoEstate@2026")
    assert hashed.startswith("$argon2id$")
    assert hashed != "CairoEstate@2026"
    assert verify_password("CairoEstate@2026", hashed) is True
    assert verify_password("WrongPassword", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password("CairoEstate@2026", "") is False
    assert verify_password("CairoEstate@2026", "corrupted-hash") is False

    with pytest.raises(ValueError):
        hash_password("")


def test_jwt_create_and_decode_error_checks() -> None:
    token = create_token(subject="user-uuid-123", extra_claims={"role": "buyer"})
    payload = decode_token(token)
    assert payload["sub"] == "user-uuid-123"
    assert payload["type"] == "access"
    assert payload["role"] == "buyer"

    expired = create_token(subject="user-uuid-123", expires_minutes=-5)
    with pytest.raises(InvalidTokenError):
        decode_token(expired)

    wrong_secret = jwt.encode(
        {"sub": "user-uuid-123"},
        "completely-wrong-secret-key-0123456789",
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(InvalidTokenError):
        decode_token(wrong_secret)

    missing_sub = jwt.encode({"type": "access"}, settings.JWT_SECRET, algorithm=JWT_ALGORITHM)
    with pytest.raises(InvalidTokenError):
        decode_token(missing_sub)

    with pytest.raises(InvalidTokenError):
        decode_token("malformed-jwt")


def test_prod_startup_safety_check(
    monkeypatch: pytest.MonkeyPatch,
    db_session_factory: sessionmaker[Session],
) -> None:
    monkeypatch.setattr(settings, "ENV", "prod")
    monkeypatch.setattr(
        settings,
        "DATABASE_URL",
        "postgresql+psycopg://aqar:prod-database-password-0123456789abcdef@localhost:5432/aqar",
    )
    for weak_secret in (
        "dev-only-change-me",
        "change-me-use-a-long-random-secret",
        "short-secret",
        "a" * 64,
    ):
        monkeypatch.setattr(settings, "JWT_SECRET", weak_secret)
        with pytest.raises(RuntimeError, match="JWT_SECRET must be a non-placeholder"):
            with TestClient(app):
                pass

    monkeypatch.setattr(
        settings,
        "JWT_SECRET",
        "prod-strong-secret-0123456789abcdef0123456789abcdef",
    )
    with TestClient(app) as prod_client:
        res = prod_client.get("/api/v1/auth/me")
        assert res.status_code == 401


def test_prod_startup_rejects_weak_database_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENV", "prod")
    monkeypatch.setattr(settings, "JWT_SECRET", "prod-strong-secret-0123456789abcdef0123456789abcdef")
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql+psycopg://aqar:aqar@localhost:5432/aqar")

    with pytest.raises(RuntimeError, match="DATABASE_URL must use a non-placeholder password"):
        with TestClient(app):
            pass


def test_rate_limit_enforcement_on_auth_login_and_chat(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "RATE_LIMIT_AUTH_PER_MIN", 2)
    for _ in range(2):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "wrong"},
        )
        assert resp.status_code == 401

    limited_login = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "wrong"},
    )
    assert limited_login.status_code == 429

    monkeypatch.setattr(settings, "RATE_LIMIT_CHAT_PER_MIN", 2)
    monkeypatch.setattr(
        chat_router,
        "run_chat",
        lambda message, session_id, user_id=None, db=None: {
            "answer": f"Echo: {message}",
            "properties": [],
            "tool_calls": [],
            "intent": "general",
        },
    )

    for idx in range(2):
        chat_ok = client.post(
            "/api/v1/chat",
            json={"message": f"Hello {idx}", "session_id": "sess_rate_limit_1"},
        )
        assert chat_ok.status_code == 200

    limited_chat = client.post(
        "/api/v1/chat",
        json={"message": "Hello 2", "session_id": "sess_rate_limit_1"},
    )
    assert limited_chat.status_code == 429
