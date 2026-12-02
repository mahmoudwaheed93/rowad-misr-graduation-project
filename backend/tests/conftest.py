from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path
from typing import Any

# Set test LLM API key before importing any application modules or settings.
os.environ.setdefault("LLM_API_KEY", "test-key")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.agent import graph as agent_graph
from app.agent import memory as agent_memory
from app.core.config import settings
from app.db.session import Base, get_db
from app.main import app


@pytest.fixture()
def memory_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path, None, None]:
    """Provide an isolated tmp_path SQLite file for LangGraph agent memory."""
    db_file = tmp_path / "agent_memory.db"
    agent_memory.close_checkpointer()
    agent_graph.get_agent.cache_clear()
    monkeypatch.setattr(settings, "AGENT_MEMORY_DB", str(db_file))
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{tmp_path / 'agent_app.db'}")
    try:
        yield db_file
    finally:
        agent_graph.get_agent.cache_clear()
        agent_memory.close_checkpointer()


@pytest.fixture()
def test_engine() -> Generator[Engine, None, None]:
    """Create an isolated in-memory SQLite StaticPool engine with FK enforcement."""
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
    try:
        yield engine
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def db_session_factory(test_engine: Engine) -> Generator[sessionmaker[Session], None, None]:
    """Provide a sessionmaker bound to test_engine and override FastAPI get_db."""
    TestingSessionLocal = sessionmaker(
        bind=test_engine,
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


@pytest.fixture()
def db_session(db_session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Yield an isolated SQLAlchemy Session backed by the StaticPool test database."""
    session = db_session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session_factory: sessionmaker[Session]) -> Generator[TestClient, None, None]:
    """Return a FastAPI TestClient wired to the isolated SQLite test database."""
    with TestClient(app) as test_client:
        yield test_client
