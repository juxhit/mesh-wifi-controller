from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from mesh.db.session import get_db
from mesh.services.config_service import ConfigService
from mesh.security.auth import auth_enabled
from mesh.web.templates_setup import templates

router = APIRouter()


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(
        request,
        "settings.html",
        {"auth_enabled": auth_enabled()},
    )


@router.get("/settings/export")
async def settings_export(include_secrets: bool = False, db: Session = Depends(get_db)):
    data = ConfigService(db).export_config(include_secrets=include_secrets)
    return JSONResponse(
        content=data,
        headers={"Content-Disposition": "attachment; filename=mesh-config.json"},
    )


@router.post("/settings/import")
async def settings_import(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    upload = form.get("config_file")
    if not upload or not hasattr(upload, "read"):
        return RedirectResponse(url="/settings?error=no_file", status_code=303)
    import json

    try:
        data = json.loads((await upload.read()).decode())
        ConfigService(db).import_config(data, include_secrets=True)
    except Exception:
        return RedirectResponse(url="/settings?error=import_failed", status_code=303)
    return RedirectResponse(url="/settings?imported=1", status_code=303)
