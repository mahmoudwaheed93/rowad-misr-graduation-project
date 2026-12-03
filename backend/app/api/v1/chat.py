from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.memory import delete_chat_checkpoint
from app.agent.service import run_chat, stream_chat
from app.core.config import settings
from app.core.deps import get_current_user, get_optional_user
from app.core.redis_client import check_rate_limit
from app.db.models import ChatMessage, ChatSession, User
from app.db.session import get_db
from app.schemas.contract import (
    ChatEvent,
    ChatMessageOut,
    ChatRequest,
    ChatSessionDetailOut,
    ChatSessionOut,
    Property,
)

logger = logging.getLogger("aqar_ai.chat")

router = APIRouter(tags=["Chat"])


class ChatResponse(BaseModel):
    """Non-streaming conversational assistant turn result."""

    session_id: str
    answer: str
    properties: list[Property] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    intent: str | None = None


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first_ip = forwarded.split(",", 1)[0].strip()
        if first_ip:
            return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_chat_rate_limit(request: Request, user: User | None) -> None:
    rate_key = f"chat:user:{user.id}" if user is not None else f"chat:ip:{_client_ip(request)}"
    if not check_rate_limit(rate_key, settings.RATE_LIMIT_CHAT_PER_MIN, 60):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many chat requests. Please wait a moment and try again.",
        )


def _format_sse(event: ChatEvent | dict[str, Any]) -> str:
    chat_event = event if isinstance(event, ChatEvent) else ChatEvent.model_validate(event)
    return f"data: {chat_event.model_dump_json()}\n\n"


@router.post("/chat", response_model=ChatResponse)
def chat_turn(
    req: ChatRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> ChatResponse:
    """Execute one non-streaming conversational assistant turn."""
    _enforce_chat_rate_limit(request, user)
    user_id = str(user.id) if user is not None else None

    try:
        chat_kwargs: dict[str, Any] = {"user_id": user_id, "db": db}
        if req.session_token is not None:
            chat_kwargs["session_token"] = req.session_token
        result = run_chat(
            req.message,
            req.session_id,
            **chat_kwargs,
        )
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc) or "Access denied for this chat session.",
        ) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Chat request failed for session_id=%s", req.session_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Chat service is temporarily unavailable.",
        ) from exc

    raw_props = result.get("properties") or []
    properties = [item if isinstance(item, Property) else Property.model_validate(item) for item in raw_props]
    return ChatResponse(
        session_id=req.session_id,
        answer=str(result.get("answer") or ""),
        properties=properties,
        tool_calls=list(result.get("tool_calls") or []),
        intent=result.get("intent"),
    )


@router.post("/chat/stream")
def chat_stream(
    req: ChatRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> StreamingResponse:
    """Stream Server-Sent Events (`ChatEvent`) for an assistant conversation turn."""
    _enforce_chat_rate_limit(request, user)
    user_id = str(user.id) if user is not None else None

    try:
        chat_kwargs: dict[str, Any] = {"user_id": user_id, "db": db}
        if req.session_token is not None:
            chat_kwargs["session_token"] = req.session_token
        iterator = iter(
            stream_chat(
                req.message,
                req.session_id,
                **chat_kwargs,
            )
        )
        first_event: ChatEvent | None = None
        initial_error: ChatEvent | None = None
        try:
            first_event = next(iterator)
        except StopIteration:
            pass
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc) or "Access denied for this chat session.",
        ) from exc
    except HTTPException:
        raise
    except Exception:
        logger.exception("Chat stream initialization failed for session_id=%s", req.session_id)
        iterator = iter(())
        first_event = None
        initial_error = ChatEvent(
            type="error",
            data={"detail": "Chat service is temporarily unavailable."},
        )

    def event_generator() -> Iterator[str]:
        if initial_error is not None:
            yield _format_sse(initial_error)
            return
        if first_event is not None:
            yield _format_sse(first_event)
        try:
            for event in iterator:
                yield _format_sse(event)
        except PermissionError as exc:
            yield _format_sse(
                ChatEvent(
                    type="error",
                    data={"detail": str(exc) or "Access denied for this chat session."},
                )
            )
        except Exception:
            logger.exception("Chat stream interrupted for session_id=%s", req.session_id)
            yield _format_sse(
                ChatEvent(
                    type="error",
                    data={"detail": "An error occurred while streaming the response."},
                )
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


def _list_user_sessions(db: Session, current_user: User) -> list[ChatSessionOut]:
    stmt = (
        select(ChatSession, func.count(ChatMessage.id).label("message_count"))
        .outerjoin(ChatMessage, ChatMessage.session_id == ChatSession.id)
        .where(ChatSession.user_id == current_user.id)
        .group_by(ChatSession.id)
        .order_by(ChatSession.updated_at.desc())
    )
    rows = db.execute(stmt).all()
    return [
        ChatSessionOut(
            id=session.id,
            user_id=session.user_id,
            title=session.title,
            created_at=session.created_at,
            updated_at=session.updated_at,
            message_count=int(msg_count or 0),
        )
        for session, msg_count in rows
    ]


def _get_user_session_detail(
    session_id: str,
    db: Session,
    current_user: User,
) -> ChatSessionDetailOut:
    session = db.scalar(
        select(ChatSession).where(
            ChatSession.id == session_id,
            ChatSession.user_id == current_user.id,
        )
    )
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found")

    messages = db.scalars(
        select(ChatMessage).where(ChatMessage.session_id == session.id).order_by(ChatMessage.created_at.asc())
    ).all()

    return ChatSessionDetailOut(
        id=session.id,
        user_id=session.user_id,
        title=session.title,
        created_at=session.created_at,
        updated_at=session.updated_at,
        message_count=len(messages),
        messages=[ChatMessageOut.model_validate(msg) for msg in messages],
    )


def _delete_user_session(
    session_id: str,
    db: Session,
    current_user: User,
) -> Response:
    session = db.scalar(
        select(ChatSession).where(
            ChatSession.id == session_id,
            ChatSession.user_id == current_user.id,
        )
    )
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found")

    try:
        delete_chat_checkpoint(session.checkpoint_id)
        db.delete(session)
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.exception("Failed to delete chat session_id=%s", session_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Chat session could not be fully deleted. Please try again.",
        ) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sessions", response_model=list[ChatSessionOut])
def list_sessions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ChatSessionOut]:
    """List chat sessions belonging to the authenticated user."""
    return _list_user_sessions(db, current_user)


@router.get("/chat/sessions", response_model=list[ChatSessionOut], include_in_schema=False)
def list_sessions_alias(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ChatSessionOut]:
    """Alias for GET /sessions."""
    return _list_user_sessions(db, current_user)


@router.get("/sessions/{session_id}", response_model=ChatSessionDetailOut)
def get_session_detail(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ChatSessionDetailOut:
    """Fetch a single chat session and its ordered message history."""
    return _get_user_session_detail(session_id, db, current_user)


@router.get(
    "/chat/sessions/{session_id}",
    response_model=ChatSessionDetailOut,
    include_in_schema=False,
)
def get_session_detail_alias(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ChatSessionDetailOut:
    """Alias for GET /sessions/{session_id}."""
    return _get_user_session_detail(session_id, db, current_user)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Delete a chat session owned by the authenticated user."""
    return _delete_user_session(session_id, db, current_user)


@router.delete(
    "/chat/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False,
)
def delete_session_alias(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Alias for DELETE /sessions/{session_id}."""
    return _delete_user_session(session_id, db, current_user)
