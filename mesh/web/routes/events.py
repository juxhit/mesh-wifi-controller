from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from mesh.db.models import Event
from mesh.db.session import get_db
from mesh.schemas.dtos import EventResponse
from mesh.web.templates_setup import templates

router = APIRouter()


@router.get("/events", response_class=HTMLResponse)
async def events_page(request: Request, db: Session = Depends(get_db)):
    events = db.query(Event).order_by(Event.created_at.desc()).limit(100).all()
    rows = []
    for e in events:
        rows.append(
            EventResponse(
                id=e.id,
                device_id=e.device_id,
                device_name=e.device.name if e.device else None,
                type=e.type,
                message=e.message,
                created_at=e.created_at,
            )
        )
    return templates.TemplateResponse(request, "events.html", {"events": rows})
