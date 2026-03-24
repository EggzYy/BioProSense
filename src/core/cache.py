"""Redis caching layer for query result caching.

Provides async get/set/invalidate with JSON serialization, configurable TTL,
and graceful fallback when Redis is unavailable.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import redis.asyncio as aioredis

from src.core.config import get_settings

logger = logging.getLogger(__name__)

DEFAULT_TTL_SECONDS = 300  # 5 minutes


class RedisCache:
    """Async Redis cache wrapper with graceful degradation.

    All public methods silently return ``None`` / ``False`` when Redis is
    unreachable so the application continues to work without caching.
    """

    def __init__(self, redis_url: str | None = None, default_ttl: int = DEFAULT_TTL_SECONDS):
        self._redis_url = redis_url or get_settings().redis_url
        self._default_ttl = default_ttl
        self._client: aioredis.Redis | None = None

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    async def connect(self) -> None:
        """Establish connection to Redis with connection pooling."""
        try:
            settings = get_settings()
            pool: aioredis.ConnectionPool = aioredis.ConnectionPool.from_url(
                self._redis_url,
                max_connections=settings.redis_max_connections,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=settings.redis_socket_timeout,
            )
            self._client = aioredis.Redis(connection_pool=pool)
            await self._client.ping()
            logger.info("Redis cache connected at %s (pool_size=%d)", self._redis_url, settings.redis_max_connections)
        except Exception:
            logger.warning("Redis unavailable at %s – caching disabled", self._redis_url)
            self._client = None

    async def disconnect(self) -> None:
        """Close the Redis connection."""
        if self._client is not None:
            try:
                await self._client.aclose()  # type: ignore[union-attr]
            except Exception:
                pass
            finally:
                self._client = None

    @property
    def is_connected(self) -> bool:
        return self._client is not None

    # ------------------------------------------------------------------
    # Core operations
    # ------------------------------------------------------------------

    async def get_cache(self, key: str) -> Any | None:
        """Retrieve a cached value by *key*.

        Returns the deserialised Python object, or ``None`` on cache miss
        or Redis failure.
        """
        if self._client is None:
            return None
        try:
            raw = await self._client.get(key)
            if raw is None:
                return None
            return json.loads(raw)
        except Exception:
            logger.debug("Cache GET failed for key=%s", key)
            return None

    async def set_cache(self, key: str, value: Any, ttl: int | None = None) -> bool:
        """Store *value* under *key* with an optional TTL (seconds).

        Returns ``True`` on success, ``False`` on failure.
        """
        if self._client is None:
            return False
        ttl = ttl if ttl is not None else self._default_ttl
        try:
            serialised = json.dumps(value, default=str)
            await self._client.set(key, serialised, ex=ttl)
            return True
        except Exception:
            logger.debug("Cache SET failed for key=%s", key)
            return False

    async def invalidate_cache(self, key: str) -> bool:
        """Delete a single cache entry.

        Returns ``True`` if the key was deleted, ``False`` otherwise.
        """
        if self._client is None:
            return False
        try:
            deleted = await self._client.delete(key)
            return deleted > 0
        except Exception:
            logger.debug("Cache INVALIDATE failed for key=%s", key)
            return False

    async def invalidate_pattern(self, pattern: str) -> int:
        """Delete all keys matching a glob *pattern*.

        Returns the number of keys deleted.
        """
        if self._client is None:
            return 0
        try:
            count = 0
            async for key in self._client.scan_iter(match=pattern):
                await self._client.delete(key)
                count += 1
            return count
        except Exception:
            logger.debug("Cache INVALIDATE_PATTERN failed for pattern=%s", pattern)
            return 0


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_cache_instance: RedisCache | None = None


async def get_redis_cache() -> RedisCache:
    """Return (and lazily initialise) the global :class:`RedisCache` instance."""
    global _cache_instance  # noqa: PLW0603
    if _cache_instance is None:
        _cache_instance = RedisCache()
        await _cache_instance.connect()
    return _cache_instance
