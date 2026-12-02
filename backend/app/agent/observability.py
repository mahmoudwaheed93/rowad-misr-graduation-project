from __future__ import annotations

import json
import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger("aqar_ai.agent")


def get_langfuse_callback(
    session_id: str,
    user_id: str | None = None,
    tags: list[str] | None = None,
) -> Any | None:
    """Safely instantiate a Langfuse LangChain CallbackHandler when credentials are configured.

    Returns None cleanly if keys are missing or if Langfuse initialization fails.
    """
    public_key = (settings.LANGFUSE_PUBLIC_KEY or "").strip()
    secret_key = (settings.LANGFUSE_SECRET_KEY or "").strip()
    if not public_key or not secret_key:
        return None

    try:
        from langfuse.langchain import CallbackHandler
    except Exception as exc:
        logger.warning("Langfuse CallbackHandler import unavailable: %s", exc)
        return None

    host = (settings.LANGFUSE_HOST or "https://cloud.langfuse.com").strip()
    kwargs: dict[str, Any] = {
        "public_key": public_key,
        "secret_key": secret_key,
        "host": host,
        "session_id": session_id,
    }
    if user_id is not None:
        kwargs["user_id"] = str(user_id)
    if tags:
        kwargs["tags"] = [str(tag) for tag in tags if str(tag).strip()]

    try:
        return CallbackHandler(**kwargs)
    except TypeError:
        try:
            return CallbackHandler(public_key=public_key)
        except Exception as exc:
            logger.warning("Langfuse CallbackHandler initialization failed: %s", exc)
            return None
    except Exception as exc:
        logger.warning("Langfuse CallbackHandler initialization failed: %s", exc)
        return None


def log_agent_run(
    session_id: str,
    intent: str,
    tools: list[str],
    latency_ms: int,
    property_count: int,
    warnings: list[str],
) -> None:
    """Emit structured JSON telemetry for one completed agent turn."""
    payload: dict[str, Any] = {
        "event": "agent_run",
        "session_id": session_id,
        "intent": intent,
        "tools": [str(tool) for tool in (tools or [])],
        "latency_ms": max(0, int(latency_ms)),
        "property_count": max(0, int(property_count)),
        "warnings": [str(warning) for warning in (warnings or [])],
        "warning_count": len(warnings or []),
    }
    logger.info(json.dumps(payload, ensure_ascii=False, default=str), extra=payload)
