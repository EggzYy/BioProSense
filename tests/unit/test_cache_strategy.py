"""Unit tests for :mod:`src.modules.bioprocess.analytics.cache_strategy`.

All tests use a mocked :class:`RedisCache` – no real Redis required.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from src.core.cache import RedisCache
from src.modules.bioprocess.analytics.cache_strategy import (
    TTL_BATCH_DATA,
    TTL_GOLDEN_BATCH,
    TTL_PCA_MODEL,
    TTL_QUALITY_METRICS,
    AnalyticsCacheManager,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def mock_cache() -> RedisCache:
    """Return a :class:`RedisCache` whose I/O methods are async mocks."""
    cache = RedisCache(redis_url="redis://localhost:6379")
    cache.get_cache = AsyncMock(return_value=None)
    cache.set_cache = AsyncMock(return_value=True)
    cache.invalidate_cache = AsyncMock(return_value=True)
    cache.invalidate_pattern = AsyncMock(return_value=0)
    return cache


@pytest.fixture()
def manager(mock_cache: RedisCache) -> AnalyticsCacheManager:
    return AnalyticsCacheManager(mock_cache)


# ---------------------------------------------------------------------------
# Key format tests
# ---------------------------------------------------------------------------


class TestKeyFormats:
    """Verify that cache keys follow the documented naming convention."""

    def test_batch_data_key(self):
        assert (
            AnalyticsCacheManager.batch_data_key("BIO-2024-001", "pH")
            == "batch:BIO-2024-001:data:pH"
        )

    def test_quality_metrics_key(self):
        assert (
            AnalyticsCacheManager.quality_metrics_key("BIO-2024-001")
            == "batch:BIO-2024-001:quality_metrics"
        )

    def test_pca_model_key(self):
        assert (
            AnalyticsCacheManager.pca_model_key("BIO-2024-001")
            == "batch:BIO-2024-001:pca_model"
        )

    def test_golden_batch_key(self):
        assert (
            AnalyticsCacheManager.golden_batch_key("mAb-A")
            == "golden_batch:mAb-A"
        )


# ---------------------------------------------------------------------------
# Batch data caching  (TTL: 5 min)
# ---------------------------------------------------------------------------


class TestBatchDataCache:
    """Cache get/set for raw time-series data."""

    @pytest.mark.asyncio
    async def test_set_uses_correct_key_and_ttl(self, manager, mock_cache):
        data = [{"time": "2024-01-01T00:00:00", "value": 7.0}]
        await manager.set_batch_data("BIO-2024-001", "pH", data)

        mock_cache.set_cache.assert_awaited_once_with(
            "batch:BIO-2024-001:data:pH", data, ttl=TTL_BATCH_DATA,
        )

    @pytest.mark.asyncio
    async def test_get_delegates_to_cache(self, manager, mock_cache):
        mock_cache.get_cache.return_value = [{"time": "t1", "value": 7.0}]
        result = await manager.get_batch_data("BIO-2024-001", "pH")

        mock_cache.get_cache.assert_awaited_once_with("batch:BIO-2024-001:data:pH")
        assert result == [{"time": "t1", "value": 7.0}]

    @pytest.mark.asyncio
    async def test_cache_miss_returns_none(self, manager, mock_cache):
        mock_cache.get_cache.return_value = None
        result = await manager.get_batch_data("BIO-2024-001", "DO")
        assert result is None

    def test_ttl_is_five_minutes(self):
        assert TTL_BATCH_DATA == 300


# ---------------------------------------------------------------------------
# Quality metrics caching  (TTL: 1 hour)
# ---------------------------------------------------------------------------


class TestQualityMetricsCache:
    """Cache get/set for quality metrics."""

    @pytest.mark.asyncio
    async def test_set_uses_correct_key_and_ttl(self, manager, mock_cache):
        metrics = {"titer": 3.5, "viability": 85.0}
        await manager.set_quality_metrics("BIO-2024-001", metrics)

        mock_cache.set_cache.assert_awaited_once_with(
            "batch:BIO-2024-001:quality_metrics", metrics, ttl=TTL_QUALITY_METRICS,
        )

    @pytest.mark.asyncio
    async def test_get_returns_cached_metrics(self, manager, mock_cache):
        expected = {"titer": 3.5}
        mock_cache.get_cache.return_value = expected
        result = await manager.get_quality_metrics("BIO-2024-001")
        assert result == expected

    @pytest.mark.asyncio
    async def test_cache_miss_returns_none(self, manager, mock_cache):
        result = await manager.get_quality_metrics("BIO-2024-001")
        assert result is None

    def test_ttl_is_one_hour(self):
        assert TTL_QUALITY_METRICS == 3600


# ---------------------------------------------------------------------------
# PCA model caching  (TTL: 1 hour)
# ---------------------------------------------------------------------------


class TestPCAModelCache:
    """Cache get/set for fitted PCA models."""

    @pytest.mark.asyncio
    async def test_set_uses_correct_key_and_ttl(self, manager, mock_cache):
        model = {"components": [[0.1, 0.2]], "variance": [0.8]}
        await manager.set_pca_model("BIO-2024-001", model)

        mock_cache.set_cache.assert_awaited_once_with(
            "batch:BIO-2024-001:pca_model", model, ttl=TTL_PCA_MODEL,
        )

    @pytest.mark.asyncio
    async def test_get_returns_cached_model(self, manager, mock_cache):
        expected = {"components": [[0.1]], "variance": [0.9]}
        mock_cache.get_cache.return_value = expected
        result = await manager.get_pca_model("BIO-2024-001")
        assert result == expected

    @pytest.mark.asyncio
    async def test_cache_miss_returns_none(self, manager, mock_cache):
        result = await manager.get_pca_model("BIO-2024-001")
        assert result is None

    def test_ttl_is_one_hour(self):
        assert TTL_PCA_MODEL == 3600


# ---------------------------------------------------------------------------
# Golden batch caching  (TTL: 24 hours)
# ---------------------------------------------------------------------------


class TestGoldenBatchCache:
    """Cache get/set for golden batch selection."""

    @pytest.mark.asyncio
    async def test_set_stores_batch_id_and_scores(self, manager, mock_cache):
        scores = {"BIO-2024-001": 92.5, "BIO-2024-002": 87.3}
        await manager.set_golden_batch("mAb-A", "BIO-2024-001", scores)

        mock_cache.set_cache.assert_awaited_once_with(
            "golden_batch:mAb-A",
            {"batch_id": "BIO-2024-001", "scores": scores},
            ttl=TTL_GOLDEN_BATCH,
        )

    @pytest.mark.asyncio
    async def test_get_returns_cached_golden_batch(self, manager, mock_cache):
        expected = {"batch_id": "BIO-2024-001", "scores": {"BIO-2024-001": 92.5}}
        mock_cache.get_cache.return_value = expected
        result = await manager.get_golden_batch("mAb-A")
        assert result == expected

    @pytest.mark.asyncio
    async def test_cache_miss_returns_none(self, manager, mock_cache):
        result = await manager.get_golden_batch("mAb-A")
        assert result is None

    def test_ttl_is_24_hours(self):
        assert TTL_GOLDEN_BATCH == 86400


# ---------------------------------------------------------------------------
# Cache invalidation
# ---------------------------------------------------------------------------


class TestCacheInvalidation:
    """Verify targeted and pattern-based invalidation."""

    @pytest.mark.asyncio
    async def test_invalidate_batch_data_uses_pattern(self, manager, mock_cache):
        mock_cache.invalidate_pattern.return_value = 3
        count = await manager.invalidate_batch_data("BIO-2024-001")

        mock_cache.invalidate_pattern.assert_awaited_once_with(
            "batch:BIO-2024-001:data:*",
        )
        assert count == 3

    @pytest.mark.asyncio
    async def test_invalidate_golden_batch_uses_exact_key(self, manager, mock_cache):
        result = await manager.invalidate_golden_batch("mAb-A")

        mock_cache.invalidate_cache.assert_awaited_once_with("golden_batch:mAb-A")
        assert result is True

    @pytest.mark.asyncio
    async def test_invalidate_all_batch_caches(self, manager, mock_cache):
        mock_cache.invalidate_pattern.return_value = 5
        count = await manager.invalidate_all_batch_caches("BIO-2024-001")

        mock_cache.invalidate_pattern.assert_awaited_once_with("batch:BIO-2024-001:*")
        assert count == 5


# ---------------------------------------------------------------------------
# Graceful fallback (cache unavailable)
# ---------------------------------------------------------------------------


class TestGracefulFallback:
    """When the underlying cache returns None/False the manager propagates it."""

    @pytest.fixture()
    def unavailable_manager(self) -> AnalyticsCacheManager:
        cache = RedisCache(redis_url="redis://localhost:6379")
        cache.get_cache = AsyncMock(return_value=None)
        cache.set_cache = AsyncMock(return_value=False)
        cache.invalidate_cache = AsyncMock(return_value=False)
        cache.invalidate_pattern = AsyncMock(return_value=0)
        return AnalyticsCacheManager(cache)

    @pytest.mark.asyncio
    async def test_get_returns_none(self, unavailable_manager):
        assert await unavailable_manager.get_batch_data("X", "pH") is None
        assert await unavailable_manager.get_quality_metrics("X") is None
        assert await unavailable_manager.get_pca_model("X") is None
        assert await unavailable_manager.get_golden_batch("X") is None

    @pytest.mark.asyncio
    async def test_set_returns_false(self, unavailable_manager):
        assert await unavailable_manager.set_batch_data("X", "pH", {}) is False
        assert await unavailable_manager.set_quality_metrics("X", {}) is False
        assert await unavailable_manager.set_pca_model("X", {}) is False
        assert await unavailable_manager.set_golden_batch("X", "Y", {}) is False

    @pytest.mark.asyncio
    async def test_invalidate_returns_false_or_zero(self, unavailable_manager):
        assert await unavailable_manager.invalidate_golden_batch("X") is False
        assert await unavailable_manager.invalidate_batch_data("X") == 0
        assert await unavailable_manager.invalidate_all_batch_caches("X") == 0
