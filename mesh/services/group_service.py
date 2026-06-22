from sqlalchemy.orm import Session

from mesh.db.models import Device, DeviceGroup
from mesh.schemas.dtos import GroupCreate, GroupResponse, GroupUpdate


def group_to_response(group: DeviceGroup) -> GroupResponse:
    device_count = len(group.devices) if group.devices is not None else 0
    return GroupResponse(
        id=group.id,
        name=group.name,
        description=group.description,
        device_count=device_count,
        created_at=group.created_at,
    )


class GroupService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_groups(self) -> list[GroupResponse]:
        groups = self.db.query(DeviceGroup).order_by(DeviceGroup.name).all()
        return [group_to_response(g) for g in groups]

    def get_group(self, group_id: int) -> DeviceGroup | None:
        return self.db.query(DeviceGroup).filter(DeviceGroup.id == group_id).first()

    def create_group(self, data: GroupCreate) -> GroupResponse:
        group = DeviceGroup(name=data.name, description=data.description)
        self.db.add(group)
        self.db.commit()
        self.db.refresh(group)
        return group_to_response(group)

    def update_group(self, group_id: int, data: GroupUpdate) -> GroupResponse | None:
        group = self.get_group(group_id)
        if not group:
            return None
        if data.name is not None:
            group.name = data.name
        if data.description is not None:
            group.description = data.description
        self.db.commit()
        self.db.refresh(group)
        return group_to_response(group)

    def delete_group(self, group_id: int) -> bool:
        group = self.get_group(group_id)
        if not group:
            return False
        self.db.query(Device).filter(Device.group_id == group_id).update({Device.group_id: None})
        self.db.delete(group)
        self.db.commit()
        return True

    def get_device_ids_in_group(self, group_id: int) -> list[int]:
        rows = self.db.query(Device.id).filter(Device.group_id == group_id, Device.enabled.is_(True)).all()
        return [r[0] for r in rows]
