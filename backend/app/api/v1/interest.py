from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, get_optional_user
from app.core.redis_client import check_rate_limit
from app.db.models import Interest, User
from app.db.session import get_db
from app.schemas.contract import InterestCreateRequest, InterestOut, InterestUpdateRequest
from app.services.interest import InterestError, create_interest

logger = logging.getLogger("aqar_ai.interest")

_RATE_LIMIT_WINDOW_SECONDS = 60

router = APIRouter(tags=["Interests"])


def _client_ip(request: Request) -> str:
    """Use the reverse-proxy supplied client IP, falling back to the socket peer."""
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_interest_rate_limit(request: Request, user: User | None) -> None:
    """Bound lead submissions by source IP and, for signed-in users, account."""
    limit = settings.RATE_LIMIT_INTEREST_PER_MIN
    keys = [f"interest:ip:{_client_ip(request)}"]
    if user is not None:
        keys.append(f"interest:user:{user.id}")

    if not all(check_rate_limit(key, limit, _RATE_LIMIT_WINDOW_SECONDS) for key in keys):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many interest requests. Please try again later.",
        )


def _handle_create_interest(
    body: InterestCreateRequest,
    db: Session,
    user: User | None,
) -> InterestOut:
    try:
        interest = create_interest(
            db=db,
            property_id=body.property_id,
            buyer_name=body.buyer_name,
            buyer_phone=body.buyer_phone,
            user_id=user.id if user is not None else None,
            session_id=body.session_id,
            buyer_email=str(body.buyer_email) if body.buyer_email else None,
            notes=body.notes,
            payment_plan=body.payment_plan,
        )
    except InterestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Unexpected error creating property interest")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to submit property interest right now.",
        ) from exc

    return InterestOut.model_validate(interest)


@router.post("/interests", response_model=InterestOut, status_code=status.HTTP_201_CREATED)
def submit_interest(
    body: InterestCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> InterestOut:
    """Create a verified buyer interest / viewing request for an indexed property."""
    _enforce_interest_rate_limit(request, user)
    return _handle_create_interest(body, db, user)


@router.post(
    "/interest",
    response_model=InterestOut,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
def submit_interest_alias(
    body: InterestCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> InterestOut:
    """Backward-compatible alias for POST /interests."""
    _enforce_interest_rate_limit(request, user)
    return _handle_create_interest(body, db, user)


@router.get("/interests", response_model=list[InterestOut])
def list_my_interests(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[InterestOut]:
    """List property interests submitted by the authenticated user."""
    rows = db.scalars(
        select(Interest).where(Interest.user_id == current_user.id).order_by(Interest.created_at.desc())
    ).all()
    return [InterestOut.model_validate(row) for row in rows]


@router.patch("/interests/{interest_id}", response_model=InterestOut)
def update_my_interest(
    interest_id: uuid.UUID,
    body: InterestUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterestOut:
    """Update status or notes on a property interest owned by the authenticated user."""
    interest = db.scalar(
        select(Interest).where(
            Interest.id == interest_id,
            Interest.user_id == current_user.id,
        )
    )
    if interest is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interest not found")

    updates = body.model_dump(exclude_unset=True)
    if "status" in updates and updates["status"] is not None:
        interest.status = updates["status"]
    if "notes" in updates:
        raw_notes = updates["notes"]
        interest.notes = (
            raw_notes.strip()[:2000] if isinstance(raw_notes, str) and raw_notes.strip() else None
        )

    db.commit()
    db.refresh(interest)
    return InterestOut.model_validate(interest)


@router.delete("/interests/{interest_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_interest(
    interest_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Delete a property interest owned by the authenticated user."""
    interest = db.scalar(
        select(Interest).where(
            Interest.id == interest_id,
            Interest.user_id == current_user.id,
        )
    )
    if interest is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interest not found")

    db.delete(interest)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
