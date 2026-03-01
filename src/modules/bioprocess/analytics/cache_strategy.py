"""Domain-specific caching strategy for batch analytics.

Wraps :class:`~src.core.cache.RedisCache` with analytics-aware key naming,
per-type TTLs, and targeted invalidation helpers.

Cache key conventions
---------------------
- ``batch:{batch_id}:data:{parameter}``   – raw time-series data  (TTL 5 min)
- ``batch:{batch_id}:quality_metrics``     – quality scores        (TTL 1 hour)
- ``batch:{batch_id}:pca_model``           – fitted PCA model      (TTL 1 hour)
- ``golden_batch:{product}``               – golden batch ID       (TTL 24 hours)
"""

from __future__ import annotations

import logging
from typing import Any

from src.core.cache import RedisCache

logger = logging.getLogger(__name__)

# TTL constants (seconds)
TTL_BATCH_DATA = 300        # 5 minutes
TTL_QUALITY_METRICS = 3600  # 1 hour
TTL_PCA_MODEL = 3600        # 1 hour
TTL_GOLDEN_BATCH = 86400    # 24 hours


class AnalyticsCacheManager:
    """High-level caching facade for batch analytics operations.

    Parameters
    ----------
    cache:
        An initialised :class:`RedisCache` instance.  All I/O is delegated
        to this object so the manager itself stays thin and testable.
    """

    def __init__(self, cache: RedisCache) -> None:
        self._cache = cache

    # ------------------------------------------------------------------
    # Key helpers
    # ------------------------------------------------------------------

    @staticmethod
    def batch_data_key(batch_id: str, parameter: str) -> str:
        """Return the cache key for raw time-series data."""
        return f"batch:{batch_id}:data:{parameter}"

    @staticmethod
    def quality_metrics_key(batch_id: str) -> str:
        """Return the cache key for quality metrics."""
        return f"batch:{batch_id}:quality_metrics"

    @staticmethod
    def pca_model_key(batch_id: str) -> str:
        """Return the cache key for a fitted PCA model."""
        return f"batch:{batch_id}:pca_model"

    @staticmethod
    def golden_batch_key(product: str) -> str:
        """Return the cache key for the golden batch of a product."""
        return f"golden_batch:{product}"

    # ------------------------------------------------------------------
    # Batch data  (TTL: 5 min)
    # ------------------------------------------------------------------

    async def get_batch_data(self, batch_id: str, parameter: str) -> Any | None:
        """Retrieve cached time-series data for *batch_id* / *parameter*."""
        key = self.batch_data_key(batch_id, parameter)
        return await self._cache.get_cache(key)

    async def set_batch_data(self, batch_id: str, parameter: str, data: Any) -> bool:
        """Cache time-series data with a 5-minute TTL."""
        key = self.batch_data_key(batch_id, parameter)
        return await self._cache.set_cache(key, data, ttl=TTL_BATCH_DATA)

    # ------------------------------------------------------------------
    # Quality metrics  (TTL: 1 hour)
    # ------------------------------------------------------------------

    async def get_quality_metrics(self, batch_id: str) -> Any | None:
        """Retrieve cached quality metrics for *batch_id*."""
        key = self.quality_metrics_key(batch_id)
        return await self._cache.get_cache(key)

    async def set_quality_metrics(self, batch_id: str, metrics: Any) -> bool:
        """Cache quality metrics with a 1-hour TTL."""
        key = self.quality_metrics_key(batch_id)
        return await self._cache.set_cache(key, metrics, ttl=TTL_QUALITY_METRICS)

    # ------------------------------------------------------------------
    # PCA model  (TTL: 1 hour)
    # ------------------------------------------------------------------

    async def get_pca_model(self, batch_id: str) -> Any | None:
        """Retrieve a cached PCA model for *batch_id*."""
        key = self.pca_model_key(batch_id)
        return await self._cache.get_cache(key)

    async def set_pca_model(self, batch_id: str, model_data: Any) -> bool:
        """Cache a PCA model with a 1-hour TTL."""
        key = self.pca_model_key(batch_id)
        return await self._cache.set_cache(key, model_data, ttl=TTL_PCA_MODEL)

    # ------------------------------------------------------------------
    # Golden batch  (TTL: 24 hours)
    # ------------------------------------------------------------------

    async def get_golden_batch(self, product: str) -> Any | None:
        """Retrieve the cached golden batch info for *product*."""
        key = self.golden_batch_key(product)
        return await self._cache.get_cache(key)

    async def set_golden_batch(self, product: str, batch_id: str, scores: Any) -> bool:
        """Cache golden batch selection with a 24-hour TTL."""
        key = self.golden_batch_key(product)
        payload = {"batch_id": batch_id, "scores": scores}
        return await self._cache.set_cache(key, payload, ttl=TTL_GOLDEN_BATCH)

    # ------------------------------------------------------------------
    # Invalidation
    # ------------------------------------------------------------------

    async def invalidate_batch_data(self, batch_id: str) -> int:
        """Invalidate all cached time-series data for *batch_id*.

        Uses a glob pattern ``batch:{batch_id}:data:*``.
        """
        pattern = f"batch:{batch_id}:data:*"
        return await self._cache.invalidate_pattern(pattern)

    async def invalidate_golden_batch(self, product: str) -> bool:
        """Invalidate the golden batch cache for *product*."""
        key = self.golden_batch_key(product)
        return await self._cache.invalidate_cache(key)

    async def invalidate_all_batch_caches(self, batch_id: str) -> int:
        """Invalidate every cache entry related to *batch_id*.

        Covers time-series data, quality metrics, and PCA model keys.
        """
        count = await self._cache.invalidate_pattern(f"batch:{batch_id}:*")
        return count
