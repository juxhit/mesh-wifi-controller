from urllib.parse import quote

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from mesh.db.models import Vendor
from mesh.db.session import get_db
from mesh.schemas.dtos import DeviceCreate
from mesh.services.device_service import DeviceService, device_to_response
from mesh.services.group_service import GroupService
from mesh.services.inspector_service import InspectorService
from mesh.services.profile_service import ProfileService
from mesh.services.sync_service import SyncService
from mesh.web.context import catalog_context, parse_firmware
from mesh.web.templates_setup import templates

router = APIRouter()


@router.get("/devices", response_class=HTMLResponse)
async def devices_page(request: Request, db: Session = Depends(get_db)):
    devices = DeviceService(db).list_devices()
    groups = GroupService(db).list_groups()
    success = request.query_params.get("success")
    return templates.TemplateResponse(
        request,
        "devices.html",
        {"devices": devices, "groups": groups, "success": success, **catalog_context()},
    )


@router.post("/devices")
async def devices_create(
    request: Request,
    name: Annotated[str, Form()],
    ip: Annotated[str, Form()],
    vendor: Annotated[str, Form()],
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    firmware: Annotated[str, Form()] = "",
    model_hint: Annotated[str, Form()] = "",
    group_id: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
):
    vendor_enum = Vendor(vendor)
    try:
        created = DeviceService(db).create_device(
            DeviceCreate(
                name=name,
                ip=ip,
                vendor=vendor_enum,
                firmware=parse_firmware(vendor_enum, firmware),
                username=username,
                password=password,
                model_hint=model_hint or None,
                group_id=int(group_id) if group_id else None,
            )
        )
    except Exception as exc:
        devices = DeviceService(db).list_devices()
        groups = GroupService(db).list_groups()
        return templates.TemplateResponse(
            request,
            "devices.html",
            {"devices": devices, "groups": groups, "error": str(exc), **catalog_context()},
            status_code=400,
        )
    device = DeviceService(db).get_device(created.id)
    if device:
        try:
            await SyncService(db).sync_device(device)
        except Exception:
            pass
    return RedirectResponse(
        url=f"/devices?success={quote(f'Устройство «{name}» добавлено')}",
        status_code=303,
    )


@router.post("/devices/{device_id}/delete")
async def devices_delete(device_id: int, db: Session = Depends(get_db)):
    DeviceService(db).delete_device(device_id)
    return RedirectResponse(url="/devices", status_code=303)


@router.post("/devices/{device_id}/test", response_class=HTMLResponse)
async def devices_test(device_id: int, request: Request, db: Session = Depends(get_db)):
    ok, message = await DeviceService(db).test_connection(device_id)
    devices = DeviceService(db).list_devices()
    groups = GroupService(db).list_groups()
    return templates.TemplateResponse(
        request,
        "devices.html",
        {"devices": devices, "groups": groups, "test_result": message, "test_ok": ok, **catalog_context()},
    )


@router.get("/devices/{device_id}/clients", response_class=HTMLResponse)
async def device_clients_page(device_id: int, request: Request, db: Session = Depends(get_db)):
    device = DeviceService(db).get_device(device_id)
    if not device:
        return RedirectResponse(url="/devices", status_code=303)
    clients = await DeviceService(db).list_clients(device_id)
    return templates.TemplateResponse(
        request,
        "clients.html",
        {"device": device_to_response(device), "clients": clients},
    )


@router.get("/devices/{device_id}/config", response_class=HTMLResponse)
async def device_config_page(
    device_id: int,
    request: Request,
    profile_id: int | None = None,
    refresh: bool = False,
    db: Session = Depends(get_db),
):
    view = await InspectorService(db).get_device_config(
        device_id, profile_id=profile_id, force_refresh=refresh
    )
    if not view:
        return RedirectResponse(url="/devices", status_code=303)
    profiles = ProfileService(db).list_profiles()
    return templates.TemplateResponse(
        request,
        "device_config.html",
        {"view": view, "profiles": profiles},
    )
