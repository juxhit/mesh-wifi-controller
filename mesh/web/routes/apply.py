from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from mesh.db.session import get_db
from mesh.services.apply_service import ApplyService
from mesh.services.device_service import DeviceService
from mesh.services.group_service import GroupService
from mesh.services.job_service import JobService, JobType
from mesh.services.preflight_service import PreflightService
from mesh.services.profile_service import ProfileService
from mesh.web.templates_setup import templates

router = APIRouter()


@router.get("/apply", response_class=HTMLResponse)
async def apply_page(request: Request, job_id: str = "", db: Session = Depends(get_db)):
    profiles = ProfileService(db).list_profiles()
    devices = DeviceService(db).list_devices()
    groups = GroupService(db).list_groups()
    job = await JobService.get_job(job_id) if job_id else None
    results = job.get("result") if job and job.get("status") == "completed" else None
    return templates.TemplateResponse(
        request,
        "apply.html",
        {
            "profiles": profiles,
            "devices": devices,
            "groups": groups,
            "results": results,
            "preview": None,
            "preflight": None,
            "job_id": job_id or None,
            "job": job,
        },
    )


@router.post("/apply/preview", response_class=HTMLResponse)
async def apply_preview(
    request: Request,
    profile_id: Annotated[int, Form()],
    device_ids: Annotated[list[int] | None, Form()] = None,
    group_id: Annotated[str, Form()] = "",
    apply_all: Annotated[str, Form()] = "",
    skip_offline: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
):
    ids = None if apply_all == "on" else device_ids
    gid = int(group_id) if group_id else None
    preview = await ApplyService(db).preview_profile(profile_id, ids, group_id=gid)
    preflight = PreflightService(db).build_preflight(preview, skip_offline=skip_offline == "on")
    profiles = ProfileService(db).list_profiles()
    devices = DeviceService(db).list_devices()
    groups = GroupService(db).list_groups()
    return templates.TemplateResponse(
        request,
        "apply.html",
        {
            "profiles": profiles,
            "devices": devices,
            "groups": groups,
            "preview": preview,
            "preflight": preflight,
            "results": None,
            "selected_profile": profile_id,
            "selected_group": gid,
            "skip_offline": skip_offline == "on",
            "job_id": None,
            "job": None,
        },
    )


@router.post("/apply", response_class=HTMLResponse)
async def apply_submit(
    request: Request,
    profile_id: Annotated[int, Form()],
    device_ids: Annotated[list[int] | None, Form()] = None,
    group_id: Annotated[str, Form()] = "",
    apply_all: Annotated[str, Form()] = "",
    skip_offline: Annotated[str, Form()] = "on",
    db: Session = Depends(get_db),
):
    ids = None if apply_all == "on" else device_ids
    gid = int(group_id) if group_id else None
    preview = await ApplyService(db).preview_profile(profile_id, ids, group_id=gid)
    preflight = PreflightService(db).build_preflight(preview, skip_offline=skip_offline == "on")
    target_ids = preflight.device_ids_to_apply
    job_id = await JobService.enqueue(
        JobType.apply,
        {"profile_id": profile_id, "device_ids": target_ids, "group_id": None},
    )
    return RedirectResponse(url=f"/apply?job_id={job_id}", status_code=303)
