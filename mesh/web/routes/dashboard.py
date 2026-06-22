from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session, joinedload

from mesh.db.models import Device, DeviceState, WifiProfile
from mesh.db.session import get_db
from mesh.schemas.dtos import DashboardStats
from mesh.services.device_service import DeviceService, device_to_response
from mesh.web.context import catalog_context
from mesh.web.templates_setup import templates

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, db: Session = Depends(get_db)):
    devices = (
        db.query(Device)
        .options(joinedload(Device.state), joinedload(Device.group))
        .order_by(Device.name)
        .all()
    )
    states = {s.device_id: s for s in db.query(DeviceState).all()}
    online = sum(1 for d in devices if states.get(d.id) and states[d.id].online)
    drift = sum(1 for d in devices if states.get(d.id) and states[d.id].drift_detected)
    profiles_count = db.query(WifiProfile).count()
    stats = DashboardStats(
        total_devices=len(devices),
        online_devices=online,
        offline_devices=len(devices) - online,
        drift_devices=drift,
        total_profiles=profiles_count,
    )
    device_rows = [device_to_response(d) for d in devices]
    clients = await DeviceService(db).list_all_clients()
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "stats": stats,
            "devices": device_rows,
            "clients": clients,
            **catalog_context(),
        },
    )


@router.post("/sync")
async def sync_now(db: Session = Depends(get_db)):
    from mesh.services.job_service import JobService, JobType

    await JobService.enqueue(JobType.sync, {})
    return RedirectResponse(url="/", status_code=303)
