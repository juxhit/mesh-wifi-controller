from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from mesh.db.session import get_db
from mesh.schemas.dtos import (
    ApplyDeviceResult,
    ApplyPreviewItem,
    ApplyRequest,
    ProfileCreate,
    ProfileResponse,
    ProfileUpdate,
)
from mesh.services.apply_service import ApplyService
from mesh.services.profile_service import ProfileService

router = APIRouter(prefix="/api/profiles", tags=["profiles"])


@router.get("", response_model=list[ProfileResponse])
def list_profiles(db: Session = Depends(get_db)):
    return ProfileService(db).list_profiles()


@router.post("", response_model=ProfileResponse, status_code=201)
def create_profile(data: ProfileCreate, db: Session = Depends(get_db)):
    return ProfileService(db).create_profile(data)


@router.get("/{profile_id}", response_model=ProfileResponse)
def get_profile(profile_id: int, db: Session = Depends(get_db)):
    profile = ProfileService(db).get_profile(profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    from mesh.services.profile_service import profile_to_response

    return profile_to_response(profile)


@router.patch("/{profile_id}", response_model=ProfileResponse)
def update_profile(profile_id: int, data: ProfileUpdate, db: Session = Depends(get_db)):
    result = ProfileService(db).update_profile(profile_id, data)
    if not result:
        raise HTTPException(status_code=404, detail="Profile not found")
    return result


@router.delete("/{profile_id}", status_code=204)
def delete_profile(profile_id: int, db: Session = Depends(get_db)):
    if not ProfileService(db).delete_profile(profile_id):
        raise HTTPException(status_code=404, detail="Profile not found")


@router.post("/apply", response_model=list[ApplyDeviceResult])
async def apply_profile(data: ApplyRequest, db: Session = Depends(get_db)):
    return await ApplyService(db).apply_profile(
        data.profile_id,
        data.device_ids,
        group_id=data.group_id,
        dry_run=data.dry_run,
    )


@router.post("/apply/preview", response_model=list[ApplyPreviewItem])
async def preview_apply(data: ApplyRequest, db: Session = Depends(get_db)):
    return await ApplyService(db).preview_profile(
        data.profile_id,
        data.device_ids,
        group_id=data.group_id,
    )
