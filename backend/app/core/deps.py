from __future__ import annotations

import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.security import decode_token
from app.db.models import User
from app.db.session import get_db

bearer_scheme = HTTPBearer(auto_error=False)


def _resolve_active_user(token: str, db: Session) -> User | None:
    """Decode JWT token and load the matching active User record."""
    payload = decode_token(token)
    user_uuid = uuid.UUID(str(payload["sub"]))
    user = db.get(User, user_uuid)
    if user is None or not user.is_active:
        return None
    return user


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """Return the authenticated User if a valid Bearer token is provided, else None."""
    if credentials is None or not credentials.credentials:
        return None
    try:
        return _resolve_active_user(credentials.credentials, db)
    except (InvalidTokenError, KeyError, ValueError, TypeError):
        return None


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Require a valid Bearer token for an active User, raising HTTP 401 otherwise."""
    auth_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or not credentials.credentials:
        raise auth_error
    try:
        user = _resolve_active_user(credentials.credentials, db)
    except (InvalidTokenError, KeyError, ValueError, TypeError) as exc:
        raise auth_error from exc
    if user is None:
        raise auth_error
    return user
