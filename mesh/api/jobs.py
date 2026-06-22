import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from mesh.db.session import get_db
from mesh.schemas.dtos import DiscoveryScanRequest
from mesh.services.job_service import JobService, JobType

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.post("/discover")
async def enqueue_discover(body: DiscoveryScanRequest, db: Session = Depends(get_db)):
    from mesh.db.models import Device

    registered_ips = {d.ip for d in db.query(Device).all()}
    job_id = await JobService.enqueue(
        JobType.discover,
        {
            "scan_mode": body.scan_mode,
            "subnet": body.subnet or "",
            "custom_subnet": body.custom_subnet or "",
            "ip_start": body.ip_start or "",
            "ip_end": body.ip_end or "",
            "exclude_ips": list(registered_ips),
        },
    )
    return {"job_id": job_id}


@router.post("/apply")
async def enqueue_apply(
    profile_id: int,
    device_ids: list[int] | None = None,
    group_id: int | None = None,
):
    job_id = await JobService.enqueue(
        JobType.apply,
        {"profile_id": profile_id, "device_ids": device_ids, "group_id": group_id},
    )
    return {"job_id": job_id}


@router.post("/sync")
async def enqueue_sync():
    job_id = await JobService.enqueue(JobType.sync, {})
    return {"job_id": job_id}


@router.get("/{job_id}")
async def get_job(job_id: str):
    job = await JobService.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/{job_id}/events")
async def stream_job_events(job_id: str):
    job = await JobService.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    async def event_generator():
        async for event in JobService.stream_events(job_id):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")
