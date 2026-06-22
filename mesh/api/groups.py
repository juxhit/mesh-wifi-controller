from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from mesh.db.session import get_db
from mesh.schemas.dtos import GroupCreate, GroupResponse, GroupUpdate
from mesh.services.group_service import GroupService

router = APIRouter(prefix="/api/groups", tags=["groups"])


@router.get("", response_model=list[GroupResponse])
def list_groups(db: Session = Depends(get_db)):
    return GroupService(db).list_groups()


@router.post("", response_model=GroupResponse, status_code=201)
def create_group(data: GroupCreate, db: Session = Depends(get_db)):
    return GroupService(db).create_group(data)


@router.patch("/{group_id}", response_model=GroupResponse)
def update_group(group_id: int, data: GroupUpdate, db: Session = Depends(get_db)):
    result = GroupService(db).update_group(group_id, data)
    if not result:
        raise HTTPException(status_code=404, detail="Group not found")
    return result


@router.delete("/{group_id}", status_code=204)
def delete_group(group_id: int, db: Session = Depends(get_db)):
    if not GroupService(db).delete_group(group_id):
        raise HTTPException(status_code=404, detail="Group not found")
