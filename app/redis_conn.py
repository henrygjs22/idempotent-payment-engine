from typing import Optional

import redis

from app.config import settings

_redis: Optional[redis.Redis] = None


def get_redis() -> redis.Redis:
    """取得共用 Redis client（lazy singleton）。"""
    global _redis
    if _redis is None:
        _redis = redis.from_url(settings.redis_url, decode_responses=True)
    return _redis


def check_redis() -> bool:
    try:
        get_redis().ping()
        return True
    except Exception:
        return False


def close_redis() -> None:
    global _redis
    if _redis is not None:
        _redis.close()
        _redis = None
