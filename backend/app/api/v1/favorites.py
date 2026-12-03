from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.models import Favorite, User
from app.db.session import get_db
from app.rag.retrieval import get_property
from app.schemas.contract import FavoriteCreateRequest, FavoriteOut, Property

logger = logging.getLogger("aqar_ai.favorites")

router = APIRouter(prefix="/favorites", tags=["Favorites"])


@router.get("", response_model=list[FavoriteOut])
def list_favorites(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[FavoriteOut]:
    """List saved favorite properties for the authenticated user ordered newest-first."""
    rows = db.scalars(
        select(Favorite).where(Favorite.user_id == current_user.id).order_by(Favorite.created_at.desc())
    ).all()
    return [FavoriteOut.model_validate(row) for row in rows]


@router.post("", response_model=FavoriteOut, status_code=status.HTTP_201_CREATED)
def add_favorite(
    body: FavoriteCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FavoriteOut:
    """Bookmark a property for the authenticated user, preferring authoritative RAG metadata."""
    cleaned_id = body.property_id.strip()
    if not cleaned_id:
        raise HTTPException(status_code=422, detail="property_id is required")

    canonical_prop: Property | None = None
    try:
        canonical_prop = get_property(cleaned_id)
    except Exception as exc:
        logger.warning("get_property failed when saving favorite %s: %s", cleaned_id, exc)
        if body.property_data is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Property lookup service is temporarily unavailable.",
            ) from exc

    if canonical_prop is None:
        if body.property_data is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Property not found")
        canonical_prop = body.property_data.model_copy(update={"property_id": cleaned_id})

    snapshot = canonical_prop.model_dump(mode="json")

    existing = db.scalar(
        select(Favorite).where(
            Favorite.user_id == current_user.id,
            Favorite.property_id == cleaned_id,
        )
    )
    if existing is not None:
        existing.property_data = snapshot
        db.commit()
        db.refresh(existing)
        return FavoriteOut.model_validate(existing)

    favorite = Favorite(
        user_id=current_user.id,
        property_id=cleaned_id[:128],
        property_data=snapshot,
    )
    try:
        db.add(favorite)
        db.commit()
        db.refresh(favorite)
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(Favorite).where(
                Favorite.user_id == current_user.id,
                Favorite.property_id == cleaned_id,
            )
        )
        if existing is not None:
            existing.property_data = snapshot
            db.commit()
            db.refresh(existing)
            return FavoriteOut.model_validate(existing)
        raise

    return FavoriteOut.model_validate(favorite)


@router.delete("/{property_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_favorite(
    property_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Remove a saved property from the authenticated user's favorites."""
    cleaned_id = property_id.strip()
    favorite = db.scalar(
        select(Favorite).where(
            Favorite.user_id == current_user.id,
            Favorite.property_id == cleaned_id,
        )
    )
    if favorite is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Favorite not found")

    db.delete(favorite)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
