from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from mesh.db.session import get_db
from mesh.schemas.dtos import GroupCreate
from mesh.services.group_service import GroupService
from mesh.web.templates_setup import templates

router = APIRouter()


@router.get("/groups", response_class=HTMLResponse)
async def groups_page(request: Request, db: Session = Depends(get_db)):
    groups = GroupService(db).list_groups()
    return templates.TemplateResponse(request, "groups.html", {"groups": groups})


@router.post("/groups")
async def groups_create(
    request: Request,
    name: Annotated[str, Form()],
    description: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
):
    try:
        GroupService(db).create_group(GroupCreate(name=name, description=description or None))
    except Exception as exc:
        groups = GroupService(db).list_groups()
        return templates.TemplateResponse(
            request, "groups.html", {"groups": groups, "error": str(exc)}, status_code=400
        )
    return RedirectResponse(url="/groups", status_code=303)


@router.post("/groups/{group_id}/delete")
async def groups_delete(group_id: int, db: Session = Depends(get_db)):
    GroupService(db).delete_group(group_id)
    return RedirectResponse(url="/groups", status_code=303)
