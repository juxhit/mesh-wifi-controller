from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from mesh.db.models import Device, Vendor
from mesh.db.session import get_db
from mesh.schemas.dtos import DiscoveredDevice
from mesh.services.discovery_service import DiscoveryService, default_ip_range
from mesh.services.job_service import JobService, JobStatus, JobType
from mesh.web.context import catalog_context
from mesh.web.templates_setup import templates

router = APIRouter()


def _discover_defaults() -> dict:
    ip_start, ip_end = default_ip_range()
    return {
        "scan_mode": "range",
        "ip_start": ip_start,
        "ip_end": ip_end,
        "results": None,
        "job_id": None,
        "error": None,
    }


@router.get("/discover", response_class=HTMLResponse)
async def discover_page(request: Request, db: Session = Depends(get_db)):
    defaults = _discover_defaults()
    return templates.TemplateResponse(
        request,
        "discover.html",
        {**defaults, **catalog_context()},
    )


@router.get("/discover/{job_id}", response_class=HTMLResponse)
async def discover_job_page(job_id: str, request: Request, db: Session = Depends(get_db)):
    defaults = _discover_defaults()
    job = await JobService.get_job(job_id)
    if job and job.get("status") == JobStatus.pending.value:
        await JobService.ensure_started(job_id, JobType.discover)
        job = await JobService.get_job(job_id)
    results = None
    error = None
    active_job_id = None
    if job:
        params = job.get("params", {})
        defaults["ip_start"] = params.get("ip_start") or defaults["ip_start"]
        defaults["ip_end"] = params.get("ip_end") or defaults["ip_end"]
        if job.get("status") == "completed":
            results = [DiscoveredDevice.model_validate(item) for item in job.get("result", [])]
        elif job.get("status") == "failed":
            error = job.get("error") or "Сканирование не удалось"
        elif job.get("status") in ("running", "pending"):
            active_job_id = job_id
    return templates.TemplateResponse(
        request,
        "discover.html",
        {
            **defaults,
            "results": results,
            "error": error,
            "job_id": active_job_id,
            "job": job,
            **catalog_context(),
        },
    )


@router.post("/discover")
async def discover_scan(
    request: Request,
    ip_start: Annotated[str, Form()] = "",
    ip_end: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
):
    defaults = _discover_defaults()
    defaults["ip_start"] = ip_start
    defaults["ip_end"] = ip_end

    if not ip_start.strip() or not ip_end.strip():
        return templates.TemplateResponse(
            request,
            "discover.html",
            {**defaults, "error": "Укажите начальный и конечный IP диапазона", **catalog_context()},
            status_code=400,
        )

    try:
        DiscoveryService()._collect_hosts("range", "", "", ip_start, ip_end)
    except ValueError as exc:
        return templates.TemplateResponse(
            request,
            "discover.html",
            {**defaults, "error": str(exc), **catalog_context()},
            status_code=400,
        )

    registered_ips = {d.ip for d in db.query(Device).all()}
    job_id = await JobService.enqueue(
        JobType.discover,
        {
            "scan_mode": "range",
            "subnet": "",
            "custom_subnet": "",
            "ip_start": ip_start.strip(),
            "ip_end": ip_end.strip(),
            "exclude_ips": list(registered_ips),
        },
    )
    return RedirectResponse(url=f"/discover/{job_id}", status_code=303)
