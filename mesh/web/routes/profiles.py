from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from mesh.db.models import SecurityType
from mesh.db.session import get_db
from mesh.schemas.dtos import ProfileCreate
from mesh.services.profile_service import ProfileService
from mesh.web.templates_setup import templates

router = APIRouter()


@router.get("/profiles", response_class=HTMLResponse)
async def profiles_page(request: Request, db: Session = Depends(get_db)):
    profiles = ProfileService(db).list_profiles()
    return templates.TemplateResponse(request, "profiles.html", {"profiles": profiles})


@router.post("/profiles")
async def profiles_create(
    request: Request,
    name: Annotated[str, Form()],
    ssid: Annotated[str, Form()],
    password: Annotated[str, Form()],
    band_2g: Annotated[str, Form()] = "on",
    band_5g: Annotated[str, Form()] = "on",
    security: Annotated[str, Form()] = "wpa2",
    is_default: Annotated[str, Form()] = "",
    guest_enabled: Annotated[str, Form()] = "",
    guest_ssid: Annotated[str, Form()] = "",
    guest_password: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
):
    try:
        ProfileService(db).create_profile(
            ProfileCreate(
                name=name,
                ssid=ssid,
                password=password,
                band_2g=band_2g == "on",
                band_5g=band_5g == "on",
                security=SecurityType(security),
                is_default=is_default == "on",
                guest_enabled=guest_enabled == "on",
                guest_ssid=guest_ssid or None,
                guest_password=guest_password or None,
            )
        )
    except Exception as exc:
        profiles = ProfileService(db).list_profiles()
        return templates.TemplateResponse(
            request,
            "profiles.html",
            {"profiles": profiles, "error": str(exc)},
            status_code=400,
        )
    return RedirectResponse(url="/profiles", status_code=303)


@router.post("/profiles/{profile_id}/delete")
async def profiles_delete(profile_id: int, db: Session = Depends(get_db)):
    ProfileService(db).delete_profile(profile_id)
    return RedirectResponse(url="/profiles", status_code=303)
