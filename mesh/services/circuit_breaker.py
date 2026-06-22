from mesh.config import get_settings
from mesh.redis_client import redis_get, redis_incr, redis_set


class CircuitBreaker:
    def __init__(self, device_id: int) -> None:
        self.device_id = device_id
        self.settings = get_settings()

    def _fail_key(self) -> str:
        return f"circuit:device:{self.device_id}:failures"

    def _open_key(self) -> str:
        return f"circuit:device:{self.device_id}:open"

    async def is_open(self) -> bool:
        val = await redis_get(self._open_key())
        return bool(val)

    async def record_failure(self) -> None:
        count = await redis_incr(self._fail_key())
        if count >= self.settings.mesh_circuit_breaker_threshold:
            await redis_set(self._open_key(), "1", ex=self.settings.mesh_circuit_breaker_ttl_seconds)

    async def record_success(self) -> None:
        await redis_set(self._fail_key(), "0")
        await redis_set(self._open_key(), "")
