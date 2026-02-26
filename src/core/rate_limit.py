"""Rate limiting utilities for API endpoints using Redis."""

import time
from functools import wraps
from typing import Callable

import redis.asyncio as redis
from fastapi import HTTPException, Request, status

from src.core.config import get_settings


class RateLimiter:
    """Redis-based rate limiter for API endpoints."""

    def __init__(self, redis_url: str = None):
        """Initialize rate limiter with Redis connection.
        
        Args:
            redis_url: Redis connection URL (defaults to settings.redis_url)
        """
        settings = get_settings()
        self.redis_url = redis_url or settings.redis_url
        self._redis_client = None

    async def get_redis(self) -> redis.Redis:
        """Get or create Redis client connection.
        
        Returns:
            Redis client instance
        """
        if self._redis_client is None:
            self._redis_client = redis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=True
            )
        return self._redis_client

    async def check_rate_limit(
        self,
        key: str,
        max_requests: int,
        window_seconds: int
    ) -> tuple[bool, int, int]:
        """Check if rate limit is exceeded for a given key.
        
        Uses sliding window algorithm with Redis sorted sets.
        
        Args:
            key: Unique identifier for rate limit (e.g., "user:123:endpoint")
            max_requests: Maximum number of requests allowed in window
            window_seconds: Time window in seconds
        
        Returns:
            Tuple of (is_allowed, current_count, retry_after_seconds)
        """
        redis_client = await self.get_redis()
        now = time.time()
        window_start = now - window_seconds

        # Use Redis pipeline for atomic operations
        pipe = redis_client.pipeline()
        
        # Remove old entries outside the window
        pipe.zremrangebyscore(key, 0, window_start)
        
        # Count current requests in window
        pipe.zcard(key)
        
        # Add current request with timestamp as score
        pipe.zadd(key, {str(now): now})
        
        # Set expiration on the key
        pipe.expire(key, window_seconds)
        
        # Execute pipeline
        results = await pipe.execute()
        current_count = results[1]  # Result of zcard

        if current_count >= max_requests:
            # Calculate retry after time
            # Get the oldest request in the window
            oldest = await redis_client.zrange(key, 0, 0, withscores=True)
            if oldest:
                oldest_timestamp = oldest[0][1]
                retry_after = int(window_seconds - (now - oldest_timestamp)) + 1
            else:
                retry_after = window_seconds
            
            return False, current_count, retry_after
        
        return True, current_count + 1, 0

    async def close(self):
        """Close Redis connection."""
        if self._redis_client:
            await self._redis_client.close()


# Global rate limiter instance
_rate_limiter = RateLimiter()


async def get_rate_limiter() -> RateLimiter:
    """Dependency to get rate limiter instance.
    
    Returns:
        RateLimiter instance
    """
    return _rate_limiter


def rate_limit(max_requests: int, window_seconds: int = 60):
    """Decorator to apply rate limiting to FastAPI endpoints.
    
    Rate limits are applied per user (based on JWT token username).
    
    Args:
        max_requests: Maximum number of requests allowed in window
        window_seconds: Time window in seconds (default 60)
    
    Example:
        @router.post("/endpoint")
        @rate_limit(max_requests=100, window_seconds=60)
        async def my_endpoint(current_user: User = Depends(get_current_user)):
            ...
    
    Raises:
        HTTPException 429: If rate limit is exceeded
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args, **kwargs):
            # Extract current_user from kwargs
            current_user = kwargs.get("current_user")
            if not current_user:
                # If no user, skip rate limiting (shouldn't happen with auth)
                return await func(*args, **kwargs)
            
            # Create rate limit key based on user and endpoint
            user_id = current_user.username
            endpoint_name = func.__name__
            rate_limit_key = f"rate_limit:{user_id}:{endpoint_name}"
            
            # Check rate limit
            limiter = await get_rate_limiter()
            is_allowed, current_count, retry_after = await limiter.check_rate_limit(
                key=rate_limit_key,
                max_requests=max_requests,
                window_seconds=window_seconds
            )
            
            if not is_allowed:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded. Maximum {max_requests} requests per {window_seconds} seconds. "
                           f"Try again in {retry_after} seconds.",
                    headers={"Retry-After": str(retry_after)}
                )
            
            # Add rate limit headers to response
            # Note: FastAPI doesn't support adding headers in decorators easily,
            # so we'll just proceed with the request
            return await func(*args, **kwargs)
        
        return wrapper
    return decorator
