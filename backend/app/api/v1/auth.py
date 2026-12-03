from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.redis_client import check_rate_limit
from app.core.security import create_token, hash_password, verify_password
from app.db.models import User
from app.db.session import get_db
from app.schemas.contract import TokenResponse, UserLoginRequest, UserOut, UserRegisterRequest

router = APIRouter(prefix="/auth", tags=["Auth"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first_ip = forwarded.split(",", 1)[0].strip()
        if first_ip:
            return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_auth_rate_limit(request: Request) -> None:
    client_ip = _client_ip(request)
    if not check_rate_limit(f"auth:{client_ip}", settings.RATE_LIMIT_AUTH_PER_MIN, 60):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication requests. Please try again later.",
        )


def _build_token_response(user: User) -> TokenResponse:
    access_token = create_token(subject=str(user.id))
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.JWT_EXPIRE_MIN * 60,
        user=UserOut.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    body: UserRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Register a new Aqar-AI user account and return a signed JWT access token."""
    _enforce_auth_rate_limit(request)

    normalized_email = str(body.email).lower().strip()
    cleaned_name = body.full_name.strip()
    if len(cleaned_name) < 2:
        raise HTTPException(
            status_code=422,
            detail="full_name must be at least 2 characters",
        )
    cleaned_phone = body.phone.strip()[:40] if body.phone and body.phone.strip() else None

    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    user = User(
        email=normalized_email,
        password_hash=hash_password(body.password),
        full_name=cleaned_name[:120],
        phone=cleaned_phone,
        is_active=True,
    )
    try:
        db.add(user)
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        ) from exc

    return _build_token_response(user)


@router.post("/login", response_model=TokenResponse, status_code=status.HTTP_200_OK)
def login(
    body: UserLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Authenticate an existing user by email and password and return a JWT token."""
    _enforce_auth_rate_limit(request)

    normalized_email = str(body.email).lower().strip()
    user = db.scalar(select(User).where(User.email == normalized_email))

    auth_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if user is None or not verify_password(body.password, user.password_hash):
        raise auth_error
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return _build_token_response(user)


@router.get("/me", response_model=UserOut, status_code=status.HTTP_200_OK)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return the authenticated user's public profile."""
    return UserOut.model_validate(current_user)
