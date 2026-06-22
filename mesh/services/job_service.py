import asyncio
import json
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, AsyncIterator

from mesh.config import get_settings
from mesh.redis_client import redis_hgetall, redis_hset, redis_lrange, redis_rpush, redis_setnx


class JobType(str, Enum):
    discover = "discover"
    apply = "apply"
    sync = "sync"


class JobStatus(str, Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"


def _job_key(job_id: str) -> str:
    return f"job:{job_id}"


def _events_key(job_id: str) -> str:
    return f"job:{job_id}:events"


class JobService:
    @staticmethod
    async def enqueue(job_type: JobType, params: dict[str, Any]) -> str:
        job_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        await redis_hset(
            _job_key(job_id),
            {
                "id": job_id,
                "type": job_type.value,
                "status": JobStatus.pending.value,
                "progress": "0",
                "scanned": "0",
                "total": "0",
                "found": "0",
                "params": json.dumps(params),
                "result": "[]",
                "error": "",
                "created_at": now,
                "finished_at": "",
            },
        )
        settings = get_settings()
        if settings.mesh_testing:
            await JobService._run_inline(job_id, job_type)
            return job_id
        try:
            from arq import create_pool
            from mesh.worker.main import get_redis_settings

            pool = await create_pool(get_redis_settings())
            await pool.enqueue_job(f"run_{job_type.value}", job_id)
            asyncio.create_task(JobService._run_if_still_pending(job_id, job_type))
        except Exception:
            await JobService._run_inline(job_id, job_type)
        return job_id

    @staticmethod
    async def try_claim(job_id: str) -> bool:
        return await redis_setnx(f"job:{job_id}:claim", "1", ex=3600)

    @staticmethod
    async def _run_if_still_pending(job_id: str, job_type: JobType, delay: float = 1.0) -> None:
        await asyncio.sleep(delay)
        job = await JobService.get_job(job_id)
        if not job or job.get("status") != JobStatus.pending.value:
            return
        await JobService._run_inline(job_id, job_type)

    @staticmethod
    async def ensure_started(job_id: str, job_type: JobType) -> None:
        job = await JobService.get_job(job_id)
        if not job or job.get("status") != JobStatus.pending.value:
            return
        await JobService._run_inline(job_id, job_type)

    @staticmethod
    async def _run_inline(job_id: str, job_type: JobType) -> None:
        if not await JobService.try_claim(job_id):
            return
        job = await JobService.get_job(job_id)
        if not job or job.get("status") in (
            JobStatus.running.value,
            JobStatus.completed.value,
            JobStatus.failed.value,
        ):
            return
        from mesh.worker import tasks

        if job_type == JobType.discover:
            await tasks._run_discover_impl(job_id)
            return
        ctx = {}
        handlers = {
            JobType.apply: tasks.run_apply,
            JobType.sync: tasks.run_sync,
        }
        await handlers[job_type](ctx, job_id)

    @staticmethod
    async def get_job(job_id: str) -> dict[str, Any] | None:
        data = await redis_hgetall(_job_key(job_id))
        if not data:
            return None
        job = dict(data)
        job["params"] = json.loads(job.get("params") or "{}")
        job["result"] = json.loads(job.get("result") or "[]")
        return job

    @staticmethod
    async def update_job(job_id: str, **fields: Any) -> None:
        payload = {
            k: json.dumps(v) if isinstance(v, (dict, list)) else str(v) for k, v in fields.items()
        }
        await redis_hset(_job_key(job_id), payload)

    @staticmethod
    async def publish_event(job_id: str, event: dict[str, Any]) -> None:
        line = json.dumps(event, ensure_ascii=False)
        await redis_rpush(_events_key(job_id), line)

    @staticmethod
    async def stream_events(job_id: str, last_index: int = 0) -> AsyncIterator[dict[str, Any]]:
        import asyncio

        index = last_index
        while True:
            items = await redis_lrange(_events_key(job_id), index, -1)
            for item in items:
                index += 1
                yield json.loads(item)
            job = await JobService.get_job(job_id)
            if not job:
                break
            if job.get("status") in (JobStatus.completed.value, JobStatus.failed.value):
                trailing = await redis_lrange(_events_key(job_id), index, -1)
                for item in trailing:
                    yield json.loads(item)
                break
            await asyncio.sleep(0.5)
