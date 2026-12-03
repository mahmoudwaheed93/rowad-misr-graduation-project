from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote, urlsplit

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1 import auth, chat, favorites, health, interest, search, stats
from app.core.config import settings
from app.core.logging import setup_logging

logger = setup_logging(settings.LOG_LEVEL)

_INSECURE_SECRET_VALUES = frozenset(
    {
        "",
        "dev-only-change-me",
        "change-me",
        "change-me-use-a-long-random-secret",
        "changeme",
        "secret",
    }
)


def validate_production_settings() -> None:
    """Reject known placeholder or undersized signing keys in production."""
    if settings.ENV.strip().lower() != "prod":
        return

    secret = (settings.JWT_SECRET or "").strip()
    if secret.lower() in _INSECURE_SECRET_VALUES or len(secret.encode("utf-8")) < 32 or len(set(secret)) < 12:
        raise RuntimeError("JWT_SECRET must be a non-placeholder secret of at least 32 bytes in production")

    database_password = unquote(urlsplit(settings.DATABASE_URL).password or "")
    if (
        database_password.lower() in _INSECURE_SECRET_VALUES
        or len(database_password.encode("utf-8")) < 32
        or len(set(database_password)) < 12
    ):
        raise RuntimeError("Production DATABASE_URL must use a non-placeholder password of at least 32 bytes")


API_V1_PREFIX = "/api/v1"
_RESERVED_EXACT_PATHS = frozenset({"api", "health", "ready", "docs", "redoc", "openapi.json"})
_DOCS_ENABLED = settings.ENV.strip().lower() != "prod"


def _resolve_frontend_dist() -> Path | None:
    """Locate built frontend/dist directory containing index.html if present."""
    candidates = (
        Path(__file__).resolve().parent.parent.parent / "frontend" / "dist",
        Path("../frontend/dist").resolve(),
    )
    for candidate in candidates:
        resolved = candidate.resolve()
        if (resolved / "index.html").is_file():
            return resolved
    return None


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Validate production security invariants and log application lifecycle events."""
    validate_production_settings()

    logger.info(
        "application_startup",
        extra={
            "service": settings.PROJECT_NAME,
            "version": settings.VERSION,
            "env": settings.ENV,
        },
    )
    try:
        yield
    finally:
        logger.info("application_shutdown", extra={"service": settings.PROJECT_NAME})


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Egyptian Real Estate RAG & Agentic AI Backend",
    docs_url="/docs" if _DOCS_ENABLED else None,
    redoc_url="/redoc" if _DOCS_ENABLED else None,
    openapi_url="/openapi.json" if _DOCS_ENABLED else None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def request_logging_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Attach X-Request-ID header and emit structured JSON request timing logs."""
    rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    started = time.perf_counter()
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR

    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = rid
        return response
    finally:
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.info(
            "http_request",
            extra={
                "rid": rid,
                "method": request.method,
                "path": request.url.path,
                "status": status_code,
                "ms": elapsed_ms,
            },
        )


app.include_router(health.router)
app.include_router(auth.router, prefix=API_V1_PREFIX)
app.include_router(search.router, prefix=API_V1_PREFIX)
app.include_router(chat.router, prefix=API_V1_PREFIX)
app.include_router(interest.router, prefix=API_V1_PREFIX)
app.include_router(favorites.router, prefix=API_V1_PREFIX)
app.include_router(stats.router, prefix=API_V1_PREFIX)


_frontend_dist = _resolve_frontend_dist()

if _frontend_dist is not None:
    _assets_dir = _frontend_dist / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="frontend-assets")

    _index_html = _frontend_dist / "index.html"

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        """Serve built SPA static files and fallback to index.html for client routes."""
        normalized = full_path.lstrip("/")
        if normalized in _RESERVED_EXACT_PATHS or normalized.startswith("api/"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

        if normalized:
            candidate = (_frontend_dist / normalized).resolve()
            if candidate.is_relative_to(_frontend_dist) and candidate.is_file():
                return FileResponse(candidate)

        return FileResponse(_index_html)
else:

    @app.get("/", include_in_schema=False)
    def root_info() -> dict[str, str]:
        """Return basic API metadata when no built frontend bundle is present."""
        return {
            "service": settings.PROJECT_NAME,
            "version": settings.VERSION,
            "docs": "/docs" if _DOCS_ENABLED else "disabled",
        }
