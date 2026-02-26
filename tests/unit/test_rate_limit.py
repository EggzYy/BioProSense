"""Unit tests for rate limiting functionality."""

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException, status

from src.core.rate_limit import RateLimiter, rate_limit


class TestRateLimiter:
    """Test suite for RateLimiter class."""

    @pytest.mark.asyncio
    async def test_rate_limiter_initialization(self):
        """Test RateLimiter initialization with default settings."""
        # Arrange & Act
        limiter = RateLimiter()
        
        # Assert
        assert limiter.redis_url is not None
        assert limiter._redis_client is None

    @pytest.mark.asyncio
    async def test_rate_limiter_custom_redis_url(self):
        """Test RateLimiter initialization with custom Redis URL."""
        # Arrange
        custom_url = "redis://custom:6379"
        
        # Act
        limiter = RateLimiter(redis_url=custom_url)
        
        # Assert
        assert limiter.redis_url == custom_url

    @pytest.mark.asyncio
    async def test_check_rate_limit_allows_first_request(self):
        """Test that first request is always allowed."""
        # Arrange
        limiter = RateLimiter()
        
        # Mock Redis client
        mock_redis = AsyncMock()
        mock_pipeline = MagicMock()
        mock_pipeline.zremrangebyscore = MagicMock(return_value=mock_pipeline)
        mock_pipeline.zcard = MagicMock(return_value=mock_pipeline)
        mock_pipeline.zadd = MagicMock(return_value=mock_pipeline)
        mock_pipeline.expire = MagicMock(return_value=mock_pipeline)
        mock_pipeline.execute = AsyncMock(return_value=[None, 0, None, None])  # zcard returns 0
        mock_redis.pipeline = MagicMock(return_value=mock_pipeline)
        mock_redis.zrange = AsyncMock(return_value=[])
        
        with patch.object(limiter, 'get_redis', AsyncMock(return_value=mock_redis)):
            # Act
            is_allowed, count, retry_after = await limiter.check_rate_limit(
                key="test:user:endpoint",
                max_requests=10,
                window_seconds=60
            )
        
        # Assert
        assert is_allowed is True
        assert count == 1
        assert retry_after == 0

    @pytest.mark.asyncio
    async def test_check_rate_limit_allows_within_limit(self):
        """Test that requests within limit are allowed."""
        # Arrange
        limiter = RateLimiter()
        
        # Mock Redis client - simulate 5 existing requests
        mock_redis = AsyncMock()
        mock_pipeline = MagicMock()
        mock_pipeline.zremrangebyscore = MagicMock(return_value=mock_pipeline)
        mock_pipeline.zcard = MagicMock(return_value=mock_pipeline)
        mock_pipeline.zadd = MagicMock(return_value=mock_pipeline)
        mock_pipeline.expire = MagicMock(return_value=mock_pipeline)
        mock_pipeline.execute = AsyncMock(return_value=[None, 5, None, None])  # zcard returns 5
        mock_redis.pipeline = MagicMock(return_value=mock_pipeline)
        mock_redis.zrange = AsyncMock(return_value=[])
        
        with patch.object(limiter, 'get_redis', AsyncMock(return_value=mock_redis)):
            # Act
            is_allowed, count, retry_after = await limiter.check_rate_limit(
                key="test:user:endpoint",
                max_requests=10,
                window_seconds=60
            )
        
        # Assert
        assert is_allowed is True
        assert count == 6
        assert retry_after == 0

    @pytest.mark.asyncio
    async def test_check_rate_limit_blocks_when_exceeded(self):
        """Test that requests are blocked when limit is exceeded."""
        # Arrange
        limiter = RateLimiter()
        
        # Mock Redis client - simulate 10 existing requests (at limit)
        mock_redis = AsyncMock()
        mock_pipeline = MagicMock()
        mock_pipeline.zremrangebyscore = MagicMock(return_value=mock_pipeline)
        mock_pipeline.zcard = MagicMock(return_value=mock_pipeline)
        mock_pipeline.zadd = MagicMock(return_value=mock_pipeline)
        mock_pipeline.expire = MagicMock(return_value=mock_pipeline)
        mock_pipeline.execute = AsyncMock(return_value=[None, 10, None, None])  # zcard returns 10
        mock_redis.pipeline = MagicMock(return_value=mock_pipeline)
        
        # Mock oldest request timestamp (50 seconds ago)
        now = time.time()
        oldest_timestamp = now - 50
        mock_redis.zrange = AsyncMock(return_value=[(str(oldest_timestamp), oldest_timestamp)])
        
        with patch.object(limiter, 'get_redis', AsyncMock(return_value=mock_redis)):
            # Act
            is_allowed, count, retry_after = await limiter.check_rate_limit(
                key="test:user:endpoint",
                max_requests=10,
                window_seconds=60
            )
        
        # Assert
        assert is_allowed is False
        assert count == 10
        assert retry_after > 0
        assert retry_after <= 11  # Should be around 10-11 seconds

    @pytest.mark.asyncio
    async def test_check_rate_limit_sliding_window(self):
        """Test that sliding window removes old entries."""
        # Arrange
        limiter = RateLimiter()
        
        # Mock Redis client
        mock_redis = AsyncMock()
        mock_pipeline = MagicMock()
        mock_pipeline.zremrangebyscore = MagicMock(return_value=mock_pipeline)
        mock_pipeline.zcard = MagicMock(return_value=mock_pipeline)
        mock_pipeline.zadd = MagicMock(return_value=mock_pipeline)
        mock_pipeline.expire = MagicMock(return_value=mock_pipeline)
        mock_pipeline.execute = AsyncMock(return_value=[None, 3, None, None])
        mock_redis.pipeline = MagicMock(return_value=mock_pipeline)
        mock_redis.zrange = AsyncMock(return_value=[])
        
        with patch.object(limiter, 'get_redis', AsyncMock(return_value=mock_redis)):
            # Act
            is_allowed, count, retry_after = await limiter.check_rate_limit(
                key="test:user:endpoint",
                max_requests=10,
                window_seconds=60
            )
        
        # Assert
        assert is_allowed is True
        
        # Verify that zremrangebyscore was called to remove old entries
        mock_pipeline.zremrangebyscore.assert_called_once()

    @pytest.mark.asyncio
    async def test_rate_limiter_close(self):
        """Test closing Redis connection."""
        # Arrange
        limiter = RateLimiter()
        mock_redis = AsyncMock()
        limiter._redis_client = mock_redis
        
        # Act
        await limiter.close()
        
        # Assert
        mock_redis.close.assert_called_once()


class TestRateLimitDecorator:
    """Test suite for rate_limit decorator."""

    @pytest.mark.asyncio
    async def test_rate_limit_decorator_allows_request(self):
        """Test that decorator allows request when under limit."""
        # Arrange
        @rate_limit(max_requests=10, window_seconds=60)
        async def test_endpoint(current_user):
            return {"status": "success"}
        
        mock_user = MagicMock()
        mock_user.username = "test_user"
        
        # Mock rate limiter to allow request
        mock_limiter = AsyncMock()
        mock_limiter.check_rate_limit.return_value = (True, 1, 0)
        
        with patch('src.core.rate_limit.get_rate_limiter', return_value=mock_limiter):
            # Act
            result = await test_endpoint(current_user=mock_user)
        
        # Assert
        assert result == {"status": "success"}
        mock_limiter.check_rate_limit.assert_called_once()

    @pytest.mark.asyncio
    async def test_rate_limit_decorator_blocks_request(self):
        """Test that decorator blocks request when limit exceeded."""
        # Arrange
        @rate_limit(max_requests=10, window_seconds=60)
        async def test_endpoint(current_user):
            return {"status": "success"}
        
        mock_user = MagicMock()
        mock_user.username = "test_user"
        
        # Mock rate limiter to block request
        mock_limiter = AsyncMock()
        mock_limiter.check_rate_limit.return_value = (False, 10, 30)
        
        with patch('src.core.rate_limit.get_rate_limiter', return_value=mock_limiter):
            # Act & Assert
            with pytest.raises(HTTPException) as exc_info:
                await test_endpoint(current_user=mock_user)
            
            assert exc_info.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS
            assert "Rate limit exceeded" in exc_info.value.detail
            assert "30 seconds" in exc_info.value.detail
            assert exc_info.value.headers["Retry-After"] == "30"

    @pytest.mark.asyncio
    async def test_rate_limit_decorator_uses_user_id(self):
        """Test that decorator creates rate limit key based on user ID."""
        # Arrange
        @rate_limit(max_requests=10, window_seconds=60)
        async def test_endpoint(current_user):
            return {"status": "success"}
        
        mock_user = MagicMock()
        mock_user.username = "specific_user"
        
        # Mock rate limiter
        mock_limiter = AsyncMock()
        mock_limiter.check_rate_limit.return_value = (True, 1, 0)
        
        with patch('src.core.rate_limit.get_rate_limiter', return_value=mock_limiter):
            # Act
            await test_endpoint(current_user=mock_user)
        
        # Assert
        call_args = mock_limiter.check_rate_limit.call_args
        assert "specific_user" in call_args.kwargs["key"]
        assert "test_endpoint" in call_args.kwargs["key"]

    @pytest.mark.asyncio
    async def test_rate_limit_decorator_skips_without_user(self):
        """Test that decorator skips rate limiting if no user provided."""
        # Arrange
        @rate_limit(max_requests=10, window_seconds=60)
        async def test_endpoint():
            return {"status": "success"}
        
        # Mock rate limiter (should not be called)
        mock_limiter = AsyncMock()
        
        with patch('src.core.rate_limit.get_rate_limiter', return_value=mock_limiter):
            # Act
            result = await test_endpoint()
        
        # Assert
        assert result == {"status": "success"}
        mock_limiter.check_rate_limit.assert_not_called()

    @pytest.mark.asyncio
    async def test_rate_limit_decorator_custom_window(self):
        """Test that decorator uses custom time window."""
        # Arrange
        @rate_limit(max_requests=50, window_seconds=120)
        async def test_endpoint(current_user):
            return {"status": "success"}
        
        mock_user = MagicMock()
        mock_user.username = "test_user"
        
        # Mock rate limiter
        mock_limiter = AsyncMock()
        mock_limiter.check_rate_limit.return_value = (True, 1, 0)
        
        with patch('src.core.rate_limit.get_rate_limiter', return_value=mock_limiter):
            # Act
            await test_endpoint(current_user=mock_user)
        
        # Assert
        call_args = mock_limiter.check_rate_limit.call_args
        assert call_args.kwargs["max_requests"] == 50
        assert call_args.kwargs["window_seconds"] == 120

    @pytest.mark.asyncio
    async def test_rate_limit_decorator_preserves_function_metadata(self):
        """Test that decorator preserves original function metadata."""
        # Arrange
        @rate_limit(max_requests=10, window_seconds=60)
        async def test_endpoint(current_user):
            """Test endpoint docstring."""
            return {"status": "success"}
        
        # Assert
        assert test_endpoint.__name__ == "test_endpoint"
        assert "Test endpoint docstring" in test_endpoint.__doc__
