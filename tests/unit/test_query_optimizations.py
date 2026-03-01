"""Unit tests for database query optimizations (Task 13.1).

Covers:
- Redis cache get/set/invalidate with mocked Redis
- Cache TTL behaviour
- Graceful fallback when Redis is unavailable
- Data streaming with chunked reads
- Composite index verification on ProcessData model
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest

from src.core.cache import DEFAULT_TTL_SECONDS, RedisCache
from src.modules.bioprocess.analytics.data_streaming import (
    stream_process_data,
    stream_process_data_to_dataframe,
)


# ======================================================================
# ProcessData composite index tests
# ======================================================================


class TestProcessDataIndexes:
    """Verify composite indexes are declared on the ProcessData model."""

    def test_batch_time_index_exists(self):
        from src.models.bioprocess import ProcessData

        index_names = {idx.name for idx in ProcessData.__table__.indexes}
        assert "idx_pd_batch_time" in index_names

    def test_param_time_index_exists(self):
        from src.models.bioprocess import ProcessData

        index_names = {idx.name for idx in ProcessData.__table__.indexes}
        assert "idx_pd_param_time" in index_names

    def test_batch_param_time_index_exists(self):
        from src.models.bioprocess import ProcessData

        index_names = {idx.name for idx in ProcessData.__table__.indexes}
        assert "idx_pd_batch_param_time" in index_names

    def test_batch_time_index_columns(self):
        from src.models.bioprocess import ProcessData

        indexes = {idx.name: idx for idx in ProcessData.__table__.indexes}
        idx = indexes["idx_pd_batch_time"]
        col_names = [c.name for c in idx.columns]
        assert col_names == ["batch_id", "time"]

    def test_param_time_index_columns(self):
        from src.models.bioprocess import ProcessData

        indexes = {idx.name: idx for idx in ProcessData.__table__.indexes}
        idx = indexes["idx_pd_param_time"]
        col_names = [c.name for c in idx.columns]
        assert col_names == ["parameter_name", "time"]


# ======================================================================
# RedisCache tests
# ======================================================================


@pytest.fixture()
def mock_redis_client():
    """Return a mocked ``redis.asyncio.Redis`` instance."""
    client = AsyncMock()
    client.ping = AsyncMock(return_value=True)
    client.get = AsyncMock(return_value=None)
    client.set = AsyncMock(return_value=True)
    client.delete = AsyncMock(return_value=1)
    client.aclose = AsyncMock()
    return client


@pytest.fixture()
def redis_cache(mock_redis_client):
    """Return a :class:`RedisCache` with an injected mock client."""
    cache = RedisCache(redis_url="redis://localhost:6379", default_ttl=300)
    cache._client = mock_redis_client
    return cache


class TestRedisCacheGetSet:
    """Test basic get / set operations."""

    @pytest.mark.asyncio
    async def test_set_cache_stores_json(self, redis_cache, mock_redis_client):
        result = await redis_cache.set_cache("key1", {"a": 1})
        assert result is True
        mock_redis_client.set.assert_awaited_once()
        call_args = mock_redis_client.set.call_args
        assert call_args[0][0] == "key1"
        assert json.loads(call_args[0][1]) == {"a": 1}

    @pytest.mark.asyncio
    async def test_get_cache_returns_deserialized(self, redis_cache, mock_redis_client):
        mock_redis_client.get.return_value = json.dumps({"a": 1})
        result = await redis_cache.get_cache("key1")
        assert result == {"a": 1}

    @pytest.mark.asyncio
    async def test_get_cache_miss_returns_none(self, redis_cache, mock_redis_client):
        mock_redis_client.get.return_value = None
        result = await redis_cache.get_cache("missing")
        assert result is None

    @pytest.mark.asyncio
    async def test_set_cache_uses_default_ttl(self, redis_cache, mock_redis_client):
        await redis_cache.set_cache("k", "v")
        call_kwargs = mock_redis_client.set.call_args
        assert call_kwargs[1]["ex"] == DEFAULT_TTL_SECONDS

    @pytest.mark.asyncio
    async def test_set_cache_custom_ttl(self, redis_cache, mock_redis_client):
        await redis_cache.set_cache("k", "v", ttl=60)
        call_kwargs = mock_redis_client.set.call_args
        assert call_kwargs[1]["ex"] == 60


class TestRedisCacheInvalidate:
    """Test cache invalidation."""

    @pytest.mark.asyncio
    async def test_invalidate_existing_key(self, redis_cache, mock_redis_client):
        mock_redis_client.delete.return_value = 1
        result = await redis_cache.invalidate_cache("key1")
        assert result is True

    @pytest.mark.asyncio
    async def test_invalidate_missing_key(self, redis_cache, mock_redis_client):
        mock_redis_client.delete.return_value = 0
        result = await redis_cache.invalidate_cache("missing")
        assert result is False

    @pytest.mark.asyncio
    async def test_invalidate_pattern(self, redis_cache, mock_redis_client):
        async def _scan_iter(match=None):
            for k in ["batch:1:data:pH", "batch:1:data:DO"]:
                yield k

        mock_redis_client.scan_iter = _scan_iter
        count = await redis_cache.invalidate_pattern("batch:1:*")
        assert count == 2


class TestRedisCacheGracefulFallback:
    """Verify the cache degrades gracefully when Redis is unavailable."""

    @pytest.fixture()
    def disconnected_cache(self):
        cache = RedisCache(redis_url="redis://localhost:6379")
        cache._client = None  # simulate no connection
        return cache

    @pytest.mark.asyncio
    async def test_get_returns_none_when_disconnected(self, disconnected_cache):
        assert await disconnected_cache.get_cache("k") is None

    @pytest.mark.asyncio
    async def test_set_returns_false_when_disconnected(self, disconnected_cache):
        assert await disconnected_cache.set_cache("k", "v") is False

    @pytest.mark.asyncio
    async def test_invalidate_returns_false_when_disconnected(self, disconnected_cache):
        assert await disconnected_cache.invalidate_cache("k") is False

    @pytest.mark.asyncio
    async def test_invalidate_pattern_returns_zero_when_disconnected(self, disconnected_cache):
        assert await disconnected_cache.invalidate_pattern("*") == 0

    def test_is_connected_false(self, disconnected_cache):
        assert disconnected_cache.is_connected is False

    @pytest.mark.asyncio
    async def test_connect_handles_unreachable_redis(self):
        cache = RedisCache(redis_url="redis://unreachable-host:6379")
        await cache.connect()  # should not raise
        assert cache.is_connected is False

    @pytest.mark.asyncio
    async def test_get_returns_none_on_exception(self, redis_cache, mock_redis_client):
        mock_redis_client.get.side_effect = Exception("connection lost")
        result = await redis_cache.get_cache("k")
        assert result is None

    @pytest.mark.asyncio
    async def test_set_returns_false_on_exception(self, redis_cache, mock_redis_client):
        mock_redis_client.set.side_effect = Exception("connection lost")
        result = await redis_cache.set_cache("k", "v")
        assert result is False


class TestRedisCacheConnection:
    """Test connect / disconnect lifecycle."""

    @pytest.mark.asyncio
    async def test_connect_success(self):
        with patch("src.core.cache.aioredis") as mock_aioredis:
            mock_client = AsyncMock()
            mock_client.ping = AsyncMock(return_value=True)
            mock_aioredis.from_url.return_value = mock_client

            cache = RedisCache(redis_url="redis://localhost:6379")
            await cache.connect()
            assert cache.is_connected is True

    @pytest.mark.asyncio
    async def test_disconnect(self, redis_cache):
        await redis_cache.disconnect()
        assert redis_cache.is_connected is False


# ======================================================================
# Data streaming tests
# ======================================================================


def _make_mock_result(rows):
    """Create a mock SQLAlchemy result with fetchall()."""
    result = MagicMock()
    result.fetchall.return_value = rows
    return result


class TestStreamProcessData:
    """Test chunked data streaming from the database."""

    @pytest.mark.asyncio
    async def test_single_chunk(self):
        rows = [
            ("2024-01-01 00:00", "BATCH-001", "pH", 7.0, "pH"),
            ("2024-01-01 01:00", "BATCH-001", "pH", 7.1, "pH"),
        ]
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[
            _make_mock_result(rows),
        ])

        chunks = []
        async for chunk in stream_process_data(session, "BATCH-001", chunk_size=5000):
            chunks.append(chunk)

        assert len(chunks) == 1
        assert len(chunks[0]) == 2
        assert list(chunks[0].columns) == ["time", "batch_id", "parameter_name", "parameter_value", "unit"]

    @pytest.mark.asyncio
    async def test_multiple_chunks(self):
        chunk1 = [("2024-01-01 00:00", "B-001", "pH", 7.0, "pH")] * 3
        chunk2 = [("2024-01-01 03:00", "B-001", "pH", 7.1, "pH")]

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[
            _make_mock_result(chunk1),
            _make_mock_result(chunk2),
        ])

        chunks = []
        async for chunk in stream_process_data(session, "B-001", chunk_size=3):
            chunks.append(chunk)

        assert len(chunks) == 2
        assert len(chunks[0]) == 3
        assert len(chunks[1]) == 1

    @pytest.mark.asyncio
    async def test_empty_result(self):
        session = AsyncMock()
        session.execute = AsyncMock(return_value=_make_mock_result([]))

        chunks = []
        async for chunk in stream_process_data(session, "BATCH-EMPTY"):
            chunks.append(chunk)

        assert len(chunks) == 0

    @pytest.mark.asyncio
    async def test_parameter_filter(self):
        rows = [("2024-01-01 00:00", "B-001", "DO", 40.0, "%")]
        session = AsyncMock()
        session.execute = AsyncMock(return_value=_make_mock_result(rows))

        chunks = []
        async for chunk in stream_process_data(session, "B-001", parameter_name="DO"):
            chunks.append(chunk)

        assert len(chunks) == 1
        # Verify the query included parameter_name filter
        call_args = session.execute.call_args_list[0]
        query_text = str(call_args[0][0])
        assert "parameter_name" in query_text


class TestStreamProcessDataToDataframe:
    """Test the convenience wrapper that collects all chunks."""

    @pytest.mark.asyncio
    async def test_collects_all_chunks(self):
        chunk1 = [("2024-01-01 00:00", "B-001", "pH", 7.0, "pH")] * 3
        chunk2 = [("2024-01-01 03:00", "B-001", "pH", 7.1, "pH")]

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[
            _make_mock_result(chunk1),
            _make_mock_result(chunk2),
        ])

        df = await stream_process_data_to_dataframe(session, "B-001", chunk_size=3)
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 4

    @pytest.mark.asyncio
    async def test_empty_returns_empty_dataframe(self):
        session = AsyncMock()
        session.execute = AsyncMock(return_value=_make_mock_result([]))

        df = await stream_process_data_to_dataframe(session, "BATCH-EMPTY")
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 0
        assert list(df.columns) == ["time", "batch_id", "parameter_name", "parameter_value", "unit"]
