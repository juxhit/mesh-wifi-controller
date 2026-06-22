import json

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from mesh.db.session import get_db
from mesh.services.config_service import ConfigService

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("/export")
def export_config(include_secrets: bool = False, db: Session = Depends(get_db)):
    data = ConfigService(db).export_config(include_secrets=include_secrets)
    return JSONResponse(
        content=data,
        headers={"Content-Disposition": "attachment; filename=mesh-config.json"},
    )


@router.post("/import")
async def import_config(
    file: UploadFile,
    include_secrets: bool = True,
    db: Session = Depends(get_db),
):
    try:
        raw = await file.read()
        data = json.loads(raw.decode())
        result = ConfigService(db).import_config(data, include_secrets=include_secrets)
        return result
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
