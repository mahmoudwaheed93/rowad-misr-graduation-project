from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from typing import Any

import redis
from redis.exceptions import RedisError

from app.core.config import settings

logger = logging.getLogger("aqar_ai.redis")

_REDIS_RETRY_COOLDOWN_SEC = 30.0
_redis_lock = threading.Lock()
_redis_client: redis.Redis | None = None
_last_failure_ts: float = 0.0

_rate_limit_lock = threading.Lock()
_in_memory_windows: dict[str, deque[float]] = {}


def _mark_redis_unavailable() -> None:
    global _redis_client, _last_failure_ts
    with _redis_lock:
        _redis_client = None
        _last_failure_ts = time.monotonic()


def get_redis_client() -> redis.Redis | None:
    """Lazily connect to Redis with a 1.5s socket timeout; return None if unavailable."""
    global _redis_client, _last_failure_ts

    if not settings.REDIS_URL:
        return None

    with _redis_lock:
        if _redis_client is not None:
            return _redis_client
        now = time.monotonic()
        if _last_failure_ts > 0 and (now - _last_failure_ts) < _REDIS_RETRY_COOLDOWN_SEC:
            return None

        try:
            client = redis.Redis.from_url(
                settings.REDIS_URL,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
                decode_responses=True,
            )
            client.ping()
            _redis_client = client
            _last_failure_ts = 0.0
            return _redis_client
        except (RedisError, OSError) as exc:
            logger.warning("Redis unavailable, using graceful fallback: %s", exc)
            _redis_client = None
            _last_failure_ts = now
            return None


def cache_get_json(key: str) -> Any | None:
    """Retrieve and decode a JSON value from Redis; returns None on miss or error."""
    client = get_redis_client()
    if client is None:
        return None
    try:
        raw = client.get(key)
        if raw is None:
            return None
        return json.loads(raw)
    except (RedisError, OSError, json.JSONDecodeError) as exc:
        logger.warning("Redis cache_get_json failed for key=%s: %s", key, exc)
        if isinstance(exc, (RedisError, OSError)):
            _mark_redis_unavailable()
        return None


def cache_set_json(key: str, value: Any, ttl_seconds: int | None = None) -> bool:
    """Serialize and store a JSON value in Redis with optional TTL; returns True on success."""
    client = get_redis_client()
    if client is None:
        return False
    ttl = ttl_seconds if ttl_seconds is not None else settings.CACHE_TTL_SECONDS
    try:
        serialized = json.dumps(value, ensure_ascii=False, default=str)
        if ttl > 0:
            client.setex(key, ttl, serialized)
        else:
            client.set(key, serialized)
        return True
    except (RedisError, OSError, TypeError, ValueError) as exc:
        logger.warning("Redis cache_set_json failed for key=%s: %s", key, exc)
        if isinstance(exc, (RedisError, OSError)):
            _mark_redis_unavailable()
        return False


def _check_rate_limit_memory(key: str, max_requests: int, window_seconds: int) -> bool:
    now = time.monotonic()
    cutoff = now - window_seconds
    with _rate_limit_lock:
        window = _in_memory_windows.setdefault(key, deque())
        while window and window[0] <= cutoff:
            window.popleft()
        if len(window) >= max_requests:
            return False
        window.append(now)
        # Periodically prune stale buckets to keep memory bounded
        if len(_in_memory_windows) > 4096:
            stale_keys = [k for k, dq in _in_memory_windows.items() if not dq or dq[-1] <= cutoff]
            for stale_key in stale_keys:
                _in_memory_windows.pop(stale_key, None)
        return True


def check_rate_limit(key: str, max_requests: int, window_seconds: int) -> bool:
    """Return True if request is allowed within the rate limit, False if exceeded.

    Uses Redis fixed-window counters when available and falls back to a thread-safe
    in-memory sliding window when Redis is unavailable.
    """
    if max_requests <= 0 or window_seconds <= 0:
        return False

    client = get_redis_client()
    if client is not None:
        bucket = int(time.time() // window_seconds)
        redis_key = f"rl:{key}:{bucket}"
        try:
            pipe = client.pipeline()
            pipe.incr(redis_key)
            pipe.ttl(redis_key)
            count, ttl = pipe.execute()
            if ttl == -1:
                client.expire(redis_key, window_seconds)
            return int(count) <= max_requests
        except (RedisError, OSError) as exc:
            logger.warning("Redis rate limit failed for key=%s, falling back to memory: %s", key, exc)
            _mark_redis_unavailable()

    return _check_rate_limit_memory(key, max_requests, window_seconds)
