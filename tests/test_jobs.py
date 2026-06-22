import pytest

from mesh.services.job_service import JobService, JobType
from mesh.redis_client import reset_memory_store


@pytest.mark.asyncio
async def test_job_discover_inline(monkeypatch):
    monkeypatch.setenv("MESH_TESTING", "true")
    from mesh.config import get_settings

    get_settings.cache_clear()
    reset_memory_store()

    job_id = await JobService.enqueue(
        JobType.discover,
        {"scan_mode": "range", "ip_start": "127.0.0.1", "ip_end": "127.0.0.1", "exclude_ips": []},
    )
    job = await JobService.get_job(job_id)
    assert job is not None
    assert job["status"] in ("completed", "failed", "running")
