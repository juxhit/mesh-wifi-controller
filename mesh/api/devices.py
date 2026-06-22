from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from mesh.db.session import get_db
from mesh.schemas.dtos import ApplyRequest, DeviceCreate, DeviceResponse, DeviceUpdate
from mesh.services.apply_service import ApplyService
from mesh.services.device_service import DeviceService

router = APIRouter(prefix="/api/devices", tags=["devices"])


@router.get("", response_model=list[DeviceResponse])
def list_devices(db: Session = Depends(get_db)):
    return DeviceService(db).list_devices()


@router.post("", response_model=DeviceResponse, status_code=201)
def create_device(data: DeviceCreate, db: Session = Depends(get_db)):
    return DeviceService(db).create_device(data)


@router.get("/{device_id}", response_model=DeviceResponse)
def get_device(device_id: int, db: Session = Depends(get_db)):
    device = DeviceService(db).get_device(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    from mesh.services.device_service import device_to_response

    return device_to_response(device)


@router.patch("/{device_id}", response_model=DeviceResponse)
def update_device(device_id: int, data: DeviceUpdate, db: Session = Depends(get_db)):
    result = DeviceService(db).update_device(device_id, data)
    if not result:
        raise HTTPException(status_code=404, detail="Device not found")
    return result


@router.delete("/{device_id}", status_code=204)
def delete_device(device_id: int, db: Session = Depends(get_db)):
    if not DeviceService(db).delete_device(device_id):
        raise HTTPException(status_code=404, detail="Device not found")


@router.post("/{device_id}/test")
async def test_device(device_id: int, db: Session = Depends(get_db)):
    ok, message = await DeviceService(db).test_connection(device_id)
    return {"success": ok, "message": message}


@router.get("/{device_id}/clients")
async def device_clients(device_id: int, db: Session = Depends(get_db)):
    from mesh.schemas.dtos import DeviceClientsResponse

    device = DeviceService(db).get_device(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    clients = await DeviceService(db).list_clients(device_id)
    return DeviceClientsResponse(device_id=device_id, device_name=device.name, clients=clients)


@router.get("/{device_id}/config")
async def device_config(
    device_id: int,
    profile_id: int | None = None,
    db: Session = Depends(get_db),
):
    from mesh.services.inspector_service import InspectorService

    view = await InspectorService(db).get_device_config(device_id, profile_id=profile_id)
    if not view:
        raise HTTPException(status_code=404, detail="Device not found")
    return view
