"""Redis connection and caching utilities."""

import asyncio
import json
from typing import Any

import redis.asyncio as redis
from redis.asyncio import Redis

from app.config import settings

# Global Redis client — scoped to the *running* event loop.
# When Celery tasks call asyncio.run(), each invocation creates (and later
# closes) its own event loop.  A Redis client created on loop A will fail with
# "Event loop is closed" when reused on loop B.  We therefore track the loop
# the client was created on and recreate the client when the loop changes.
_redis_client: Redis | None = None
_redis_loop: asyncio.AbstractEventLoop | None = None


async def get_redis() -> Redis:
    """
    Get or create Redis client instance.

    The client is automatically recreated when the running event loop differs
    from the one the client was originally created on (common in Celery tasks
    that use ``asyncio.run()``).

    Returns:
        Redis: Redis async client
    """
    global _redis_client, _redis_loop

    loop = asyncio.get_running_loop()
    if _redis_client is not None and (_redis_loop is None or _redis_loop.is_closed() or _redis_loop is not loop):
        # Stale client — silently discard (the old loop is already closed so
        # we cannot await close()).
        _redis_client = None
        _redis_loop = None

    if _redis_client is None:
        _redis_client = redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            max_connections=settings.redis_max_connections,
        )
        _redis_loop = loop

    return _redis_client


async def get_cache(key: str) -> Any | None:
    """
    Get value from Redis cache.

    Args:
        key: Cache key

    Returns:
        Cached value or None
    """
    client = await get_redis()
    value = await client.get(key)
    if value:
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return None


async def set_cache(
    key: str,
    value: Any,
    ttl: int | None = None,
) -> None:
    """
    Set value in Redis cache.

    Args:
        key: Cache key
        value: Value to cache
        ttl: Time to live in seconds (default: settings.redis_cache_ttl)
    """
    client = await get_redis()
    if ttl is None:
        ttl = settings.redis_cache_ttl

    if isinstance(value, (dict, list)):
        value = json.dumps(value)

    await client.setex(key, ttl, value)


async def delete_cache(key: str) -> None:
    """
    Delete key from Redis cache.

    Args:
        key: Cache key
    """
    client = await get_redis()
    await client.delete(key)


async def delete_cache_pattern(pattern: str) -> None:
    """
    Delete all keys matching pattern from Redis cache.

    Args:
        pattern: Key pattern (e.g., "workspace:123:*")
    """
    client = await get_redis()
    async for key in client.scan_iter(match=pattern):
        await client.delete(key)


async def cache_key_exists(key: str) -> bool:
    """
    Check if cache key exists.

    Args:
        key: Cache key

    Returns:
        True if key exists
    """
    client = await get_redis()
    return await client.exists(key) > 0


async def init_redis() -> None:
    """Initialize and test Redis connection."""
    client = await get_redis()
    await client.ping()


async def acquire_lock(
    key: str,
    timeout: int = 600,
    blocking: bool = False,
) -> bool:
    """
    Acquire a distributed lock using Redis SET NX EX.

    Args:
        key: Lock key (e.g., "lock:recommendation_task")
        timeout: Lock TTL in seconds (auto-release safety net)
        blocking: If False, return immediately if lock is held

    Returns:
        True if lock was acquired, False if already held
    """
    client = await get_redis()
    acquired = await client.set(key, "1", nx=True, ex=timeout)
    return acquired is not None


async def release_lock(key: str) -> None:
    """
    Release a distributed lock.

    Args:
        key: Lock key to release
    """
    client = await get_redis()
    await client.delete(key)


async def close_redis() -> None:
    """Close Redis connection."""
    global _redis_client, _redis_loop
    if _redis_client is not None:
        await _redis_client.close()
        _redis_client = None
        _redis_loop = None
