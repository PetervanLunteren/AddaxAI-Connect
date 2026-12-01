"""The API's one connection to Redis, for everything that is not a queue."""
from typing import Optional

import redis.asyncio as aioredis

from shared.config import get_settings

_redis: Optional[aioredis.Redis] = None


def redis_client() -> aioredis.Redis:
    """One connection pool for the process, created on first use."""
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(get_settings().redis_url, decode_responses=True)
    return _redis
