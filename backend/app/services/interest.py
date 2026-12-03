from __future__ import annotations

import re
import uuid

from sqlalchemy.orm import Session

from app.db.models import Interest
from app.rag.retrieval import get_property

PHONE_RE = re.compile(r"^(?:\+20|0)1[0125][0-9]{8}$")


class InterestError(ValueError):
    """Domain validation error raised when creating a buyer property interest."""


def _coerce_user_id(user_id: uuid.UUID | str | None) -> uuid.UUID | None:
    if user_id is None:
        return None
    if isinstance(user_id, uuid.UUID):
        return user_id
    raw = str(user_id).strip()
    if not raw:
        return None
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise InterestError("Invalid user identifier") from exc


def create_interest(
    db: Session,
    property_id: str,
    buyer_name: str,
    buyer_phone: str,
    user_id: uuid.UUID | str | None = None,
    session_id: str | None = None,
    buyer_email: str | None = None,
    notes: str | None = None,
    payment_plan: str | None = None,
) -> Interest:
    """Validate buyer details, verify listing from RAG store, and persist an Interest row."""
    cleaned_property_id = (property_id or "").strip()
    if not cleaned_property_id:
        raise InterestError("property_id is required")

    cleaned_name = (buyer_name or "").strip()
    if len(cleaned_name) < 3:
        raise InterestError("buyer_name must be at least 3 characters")

    normalized_phone = re.sub(r"[\s-]+", "", (buyer_phone or "").strip())
    if not PHONE_RE.match(normalized_phone):
        raise InterestError("Invalid Egyptian mobile phone number (expected 01XXXXXXXXX or +201XXXXXXXXX)")

    prop = get_property(cleaned_property_id)
    if prop is None:
        raise InterestError("property not found")

    down_payment_egp: float | None = None
    estimated_monthly_egp: float | None = None
    if prop.transaction_type == "sale" and prop.price is not None and prop.price > 0:
        down_payment_egp = round(prop.price * 0.10, 2)
        estimated_monthly_egp = round((prop.price * 0.90) / 96.0, 2)

    resolved_user_id = _coerce_user_id(user_id)
    cleaned_session_id = (
        session_id.strip()[:64] if isinstance(session_id, str) and session_id.strip() else None
    )
    cleaned_email = (
        str(buyer_email).strip().lower()[:255]
        if isinstance(buyer_email, str) and buyer_email.strip()
        else None
    )
    cleaned_notes = notes.strip()[:2000] if isinstance(notes, str) and notes.strip() else None
    cleaned_plan = (
        payment_plan.strip()[:120] if isinstance(payment_plan, str) and payment_plan.strip() else None
    )

    interest = Interest(
        user_id=resolved_user_id,
        session_id=cleaned_session_id,
        property_id=prop.property_id[:128],
        property_title=(prop.title or prop.property_id)[:300],
        transaction_type=prop.transaction_type,
        price_period=prop.price_period,
        location=prop.location[:255] if prop.location else None,
        price_egp=prop.price,
        source=(prop.source or "Unknown")[:64],
        source_type=prop.source_type,
        listing_url=prop.url,
        source_file=prop.source_file[:512] if prop.source_file else None,
        chunk_id=prop.chunk_id[:128] if prop.chunk_id else None,
        buyer_name=cleaned_name[:120],
        buyer_phone=normalized_phone[:40],
        buyer_email=cleaned_email,
        notes=cleaned_notes,
        down_payment_egp=down_payment_egp,
        estimated_monthly_egp=estimated_monthly_egp,
        payment_plan=cleaned_plan,
        status="pending",
    )

    try:
        db.add(interest)
        db.commit()
        db.refresh(interest)
    except Exception:
        db.rollback()
        raise

    return interest
