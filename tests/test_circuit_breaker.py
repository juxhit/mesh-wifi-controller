import pytest

from mesh.services.circuit_breaker import CircuitBreaker
from mesh.redis_client import reset_memory_store


@pytest.mark.asyncio
async def test_circuit_breaker_opens_after_failures(monkeypatch):
    monkeypatch.setenv("MESH_TESTING", "true")
    monkeypatch.setenv("MESH_CIRCUIT_BREAKER_THRESHOLD", "2")
    from mesh.config import get_settings

    get_settings.cache_clear()
    reset_memory_store()

    cb = CircuitBreaker(99)
    assert not await cb.is_open()
    await cb.record_failure()
    await cb.record_failure()
    assert await cb.is_open()
