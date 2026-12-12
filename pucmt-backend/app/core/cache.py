import json, functools
from typing import Any, Optional
import redis.asyncio as aioredis
from loguru import logger
from app.core.config import settings

_redis_pool = None

async def get_redis():
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = aioredis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True, max_connections=20)
    return _redis_pool

async def close_redis():
    global _redis_pool
    if _redis_pool:
        await _redis_pool.aclose()
        _redis_pool = None

async def cache_get(key):
    try:
        r = await get_redis()
        raw = await r.get(key)
        return json.loads(raw) if raw else None
    except Exception as exc:
        logger.warning("Cache GET failed {}: {}", key, exc)
        return None

async def cache_set(key, value, ttl=settings.cache_ttl_seconds):
    try:
        r = await get_redis()
        await r.setex(key, ttl, json.dumps(value, default=str))
        return True
    except Exception as exc:
        logger.warning("Cache SET failed {}: {}", key, exc)
        return False

async def cache_delete(key):
    try:
        r = await get_redis()
        await r.delete(key)
        return True
    except: return False

async def cache_clear_pattern(pattern):
    try:
        r = await get_redis()
        keys = await r.keys(pattern)
        return await r.delete(*keys) if keys else 0
    except: return 0
