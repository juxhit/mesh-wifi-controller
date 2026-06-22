import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from mesh.db.models import Device
from mesh.db.session import get_db
from mesh.schemas.dtos import DiscoveryScanRequest, DiscoveryScanResponse, DiscoveredDevice
from mesh.services.discovery_service import DiscoveryService
from mesh.services.job_service import JobService, JobType

router = APIRouter(prefix="/api/discovery", tags=["discovery"])


@router.post("/scan", response_model=DiscoveryScanResponse)
async def scan_network(body: DiscoveryScanRequest | None = None, db: Session = Depends(get_db)):
    body = body or DiscoveryScanRequest()
    registered_ips = {d.ip for d in db.query(Device).all()}
    service = DiscoveryService(exclude_ips=registered_ips)

    started = time.perf_counter()
    try:
        devices, scanned_labels, scanned_hosts = await service.scan(
            scan_mode=body.scan_mode,
            subnet=body.subnet or "",
            custom_subnet=body.custom_subnet or "",
            ip_start=body.ip_start or "",
            ip_end=body.ip_end or "",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    duration = time.perf_counter() - started

    result_devices: list[DiscoveredDevice] = []
    for device in devices:
        result_devices.append(
            device.model_copy(update={"already_registered": device.ip in registered_ips})
        )

    return DiscoveryScanResponse(
        subnets=scanned_labels,
        devices=result_devices,
        scanned_hosts=scanned_hosts,
        duration_seconds=round(duration, 2),
    )


@router.post("/scan/async")
async def scan_network_async(body: DiscoveryScanRequest | None = None, db: Session = Depends(get_db)):
    body = body or DiscoveryScanRequest()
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
