import json
from typing import Any

from mesh.config import get_settings

_redis_client = None
_memory_store: dict[str, Any] = {}


def _use_memory() -> bool:
    settings = get_settings()
    return settings.mesh_testing or not settings.mesh_redis_url.strip()


async def get_redis():
    global _redis_client
    if _use_memory():
        return None
    if _redis_client is None:
        from redis.asyncio import Redis

        _redis_client = Redis.from_url(get_settings().mesh_redis_url, decode_responses=True)
    return _redis_client


async def ping_redis() -> bool:
    if _use_memory():
        return True
    try:
        client = await get_redis()
        return bool(await client.ping())
    except Exception:
        return False


async def redis_hset(key: str, mapping: dict[str, str]) -> None:
    if _use_memory():
        _memory_store.setdefault(key, {}).update(mapping)
        return
    client = await get_redis()
    await client.hset(key, mapping=mapping)


async def redis_hgetall(key: str) -> dict[str, str]:
    if _use_memory():
        return dict(_memory_store.get(key, {}))
    client = await get_redis()
    return await client.hgetall(key)


async def redis_rpush(key: str, value: str) -> None:
    if _use_memory():
        _memory_store.setdefault(key, []).append(value)
        return
    client = await get_redis()
    await client.rpush(key, value)


async def redis_lrange(key: str, start: int, end: int) -> list[str]:
    if _use_memory():
        items = _memory_store.get(key, [])
        return items[start : end + 1]
    client = await get_redis()
    return await client.lrange(key, start, end)


async def redis_get(key: str) -> str | None:
    if _use_memory():
        val = _memory_store.get(key)
        return val if isinstance(val, str) else None
    client = await get_redis()
    return await client.get(key)


async def redis_set(key: str, value: str, ex: int | None = None) -> None:
    if _use_memory():
        _memory_store[key] = value
        return
    client = await get_redis()
    await client.set(key, value, ex=ex)


async def redis_setnx(key: str, value: str, ex: int | None = None) -> bool:
    if _use_memory():
        if key in _memory_store:
            return False
        _memory_store[key] = value
        return True
    client = await get_redis()
    return bool(await client.set(key, value, nx=True, ex=ex))


async def redis_incr(key: str) -> int:
    if _use_memory():
        _memory_store[key] = int(_memory_store.get(key, 0)) + 1
        return int(_memory_store[key])
    client = await get_redis()
    return int(await client.incr(key))


def reset_memory_store() -> None:
    _memory_store.clear()
