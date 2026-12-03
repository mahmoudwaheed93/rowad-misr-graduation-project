from __future__ import annotations

import atexit
import logging
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import ChatMessage, ChatSession

logger = logging.getLogger("aqar_ai.agent.memory")

try:
    from langgraph.checkpoint.memory import MemorySaver
except Exception:  # pragma: no cover
    MemorySaver = None  # type: ignore[assignment,misc]

try:
    from langgraph.checkpoint.sqlite import SqliteSaver
except Exception:  # pragma: no cover
    SqliteSaver = None  # type: ignore[assignment,misc]

try:
    from langgraph.checkpoint.postgres import PostgresSaver
except Exception:  # pragma: no cover
    PostgresSaver = None  # type: ignore[assignment,misc]

try:
    from psycopg_pool import ConnectionPool
except Exception:  # pragma: no cover
    ConnectionPool = None  # type: ignore[assignment,misc]

_checkpoint_lock = threading.Lock()
_pg_pool: Any = None
_sqlite_conn: sqlite3.Connection | None = None


def _normalize_postgres_dsn(database_url: str | None) -> str | None:
    """Convert SQLAlchemy PostgreSQL URLs to a libpq/psycopg-compatible DSN if applicable."""
    url = (database_url or "").strip()
    if not url:
        return None
    for prefix in ("postgresql+psycopg://", "postgresql+psycopg2://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql://" + url[len(prefix) :]
    if url.startswith("postgresql://"):
        return url
    return None


def _try_postgres_checkpointer() -> Any | None:
    """Attempt to initialize PostgresSaver with a 2s connectivity timeout."""
    global _pg_pool

    dsn = _normalize_postgres_dsn(settings.DATABASE_URL)
    if not dsn or PostgresSaver is None or ConnectionPool is None:
        return None

    pool: Any = None
    try:
        pool_kwargs = {
            "autocommit": True,
            "prepare_threshold": 0,
            "connect_timeout": 2,
        }
        try:
            pool = ConnectionPool(
                conninfo=dsn,
                min_size=1,
                max_size=10,
                open=False,
                kwargs=pool_kwargs,
            )
        except TypeError:
            pool = ConnectionPool(conninfo=dsn, min_size=1, max_size=10, kwargs=pool_kwargs)

        if hasattr(pool, "open"):
            pool.open(wait=True, timeout=2.0)
        elif hasattr(pool, "wait"):
            pool.wait(timeout=2.0)

        with pool.connection(timeout=2.0) as conn:
            conn.execute("SELECT 1")

        saver = PostgresSaver(pool)
        saver.setup()
        _pg_pool = pool
        logger.info("Initialized LangGraph PostgresSaver checkpointer.")
        return saver
    except Exception as exc:
        logger.warning("PostgresSaver unavailable, falling back to SqliteSaver: %s", exc)
        if pool is not None:
            try:
                pool.close()
            except Exception:
                pass
        return None


def _try_sqlite_checkpointer() -> Any | None:
    """Attempt to initialize SqliteSaver with WAL mode enabled."""
    global _sqlite_conn

    if SqliteSaver is None:
        return None

    conn: sqlite3.Connection | None = None
    try:
        raw_path = (settings.AGENT_MEMORY_DB or "./data/agent_memory.db").strip() or "./data/agent_memory.db"
        if raw_path != ":memory:":
            db_path = Path(raw_path)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            target = str(db_path)
        else:
            target = ":memory:"

        conn = sqlite3.connect(target, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")

        saver = SqliteSaver(conn)
        saver.setup()
        _sqlite_conn = conn
        logger.info("Initialized LangGraph SqliteSaver checkpointer at %s.", target)
        return saver
    except Exception as exc:
        logger.warning("SqliteSaver unavailable, falling back to MemorySaver: %s", exc)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        return None


@lru_cache(maxsize=1)
def get_checkpointer() -> Any:
    """Return a cached LangGraph checkpointer: PostgresSaver -> SqliteSaver -> MemorySaver."""
    with _checkpoint_lock:
        pg_saver = _try_postgres_checkpointer()
        if pg_saver is not None:
            return pg_saver

        sqlite_saver = _try_sqlite_checkpointer()
        if sqlite_saver is not None:
            return sqlite_saver

        logger.warning(
            "Both PostgresSaver and SqliteSaver are unavailable; falling back to in-memory MemorySaver."
        )
        if MemorySaver is not None:
            return MemorySaver()
        logger.error("LangGraph MemorySaver could not be imported; returning None checkpointer.")
        return None


def close_checkpointer() -> None:
    """Cleanly close open checkpointer connections/pools and clear the checkpointer cache."""
    global _pg_pool, _sqlite_conn
    with _checkpoint_lock:
        if _pg_pool is not None:
            try:
                _pg_pool.close()
            except Exception as exc:
                logger.warning("Error closing PostgresSaver connection pool: %s", exc)
            finally:
                _pg_pool = None

        if _sqlite_conn is not None:
            try:
                _sqlite_conn.close()
            except Exception as exc:
                logger.warning("Error closing SqliteSaver connection: %s", exc)
            finally:
                _sqlite_conn = None

        get_checkpointer.cache_clear()


def delete_chat_checkpoint(thread_id: str) -> None:
    """Remove all graph state associated with a deleted chat session."""
    saver = get_checkpointer()
    delete_thread = getattr(saver, "delete_thread", None)
    if not callable(delete_thread):
        raise RuntimeError("The configured LangGraph checkpointer cannot delete threads")
    delete_thread(thread_id)


atexit.register(close_checkpointer)


def _build_session_title(user_message: str) -> str:
    collapsed = " ".join((user_message or "").split())
    title = collapsed[:60].strip()
    return title or "New Conversation"


def _normalize_json_records(records: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for item in records or []:
        if hasattr(item, "model_dump"):
            normalized.append(item.model_dump(mode="json"))
        elif isinstance(item, dict):
            normalized.append(dict(item))
    return normalized


def persist_chat_turn(
    db: Session,
    session_id: str,
    user_id: UUID | str | None,
    user_message: str,
    assistant_message: str,
    properties: list[dict[str, Any]],
    tool_calls: list[dict[str, Any]],
) -> None:
    """Persist a user + assistant turn to chat_sessions and chat_messages with ownership enforcement."""
    resolved_user_id: UUID | None = None
    if user_id is not None:
        resolved_user_id = user_id if isinstance(user_id, UUID) else UUID(str(user_id))

    existing = db.get(ChatSession, session_id)
    if existing is None:
        raise PermissionError("Chat session no longer exists")
    if existing.user_id != resolved_user_id:
        raise PermissionError("Session belongs to another user")
    now = datetime.now(UTC)
    if existing.title == "New Conversation":
        existing.title = _build_session_title(user_message)
    existing.updated_at = now

    safe_properties = _normalize_json_records(properties)
    safe_tool_calls = _normalize_json_records(tool_calls)

    user_row = ChatMessage(
        session_id=session_id,
        role="user",
        content=user_message,
        properties_json=[],
        tool_calls_json=[],
        created_at=now,
    )
    assistant_row = ChatMessage(
        session_id=session_id,
        role="assistant",
        content=assistant_message,
        properties_json=safe_properties,
        tool_calls_json=safe_tool_calls,
        created_at=now + timedelta(microseconds=1),
    )

    try:
        db.add(user_row)
        db.add(assistant_row)
        db.commit()
    except Exception:
        db.rollback()
        raise
