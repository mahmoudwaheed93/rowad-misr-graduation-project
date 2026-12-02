from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Response, status

from app.core.config import settings
from app.core.redis_client import get_redis_client
from app.db.session import check_db_connection
from app.rag.vector_store import get_qdrant_client
from app.schemas.contract import HealthResponse, ReadyResponse

logger = logging.getLogger("aqar_ai.health")

router = APIRouter(tags=["Health"])


def _probe_database() -> Literal["connected", "unavailable"]:
    try:
        return "connected" if check_db_connection() else "unavailable"
    except Exception:
        return "unavailable"


def _probe_redis() -> Literal["connected", "unavailable"]:
    try:
        client = get_redis_client()
        if client is None:
            return "unavailable"
        ping = getattr(client, "ping", None)
        if callable(ping):
            ping()
        return "connected"
    except Exception:
        return "unavailable"


def _probe_qdrant() -> Literal["connected", "unavailable"]:
    try:
        client = get_qdrant_client()
        client.get_collections()
        return "connected"
    except Exception:
        return "unavailable"


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Report overall liveness and connectivity of PostgreSQL, Qdrant, and Redis."""
    database_status = _probe_database()
    qdrant_status = _probe_qdrant()
    redis_status = _probe_redis()

    all_connected = (
        database_status == "connected" and qdrant_status == "connected" and redis_status == "connected"
    )
    overall_status: Literal["ok", "degraded"] = "ok" if all_connected else "degraded"

    return HealthResponse(
        status=overall_status,
        service=settings.PROJECT_NAME,
        version=settings.VERSION,
        env=settings.ENV,
        database=database_status,
        qdrant=qdrant_status,
        redis=redis_status,
    )


@router.get("/ready", response_model=ReadyResponse)
def readiness_check(response: Response) -> ReadyResponse:
    """Probe Qdrant vector index point count alongside database and cache availability."""
    database_status = _probe_database()
    redis_status = _probe_redis()

    try:
        client = get_qdrant_client()
        count_res = client.count(settings.QDRANT_COLLECTION, exact=False)
        points = int(getattr(count_res, "count", 0) or 0)
    except Exception as exc:
        logger.warning("Readiness Qdrant probe failed: %s", type(exc).__name__)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadyResponse(
            status="degraded",
            points=0,
            database=database_status,
            redis=redis_status,
            error=f"Qdrant unavailable ({type(exc).__name__})",
        )

    readiness_status: Literal["ready", "empty_index"] = "ready" if points > 0 else "empty_index"
    return ReadyResponse(
        status=readiness_status,
        points=points,
        database=database_status,
        redis=redis_status,
        error=None,
    )
