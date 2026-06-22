from datetime import datetime, timezone

import asyncio

from sqlalchemy.orm import Session, joinedload

from mesh.adapters.registry import get_adapter_for_device
from mesh.catalog import resolve_adapter_class
from mesh.db.models import Device, DeviceState, Event, EventType, WifiProfile
from mesh.schemas.dtos import ClientResponse, DashboardClientRow, DeviceCreate, DeviceResponse, DeviceUpdate
from mesh.security.vault import get_vault


def _ensure_state(db: Session, device: Device) -> DeviceState:
    if device.state is None:
        state = DeviceState(device_id=device.id)
        db.add(state)
        db.flush()
        device.state = state
    return device.state


def device_to_response(device: Device) -> DeviceResponse:
    state = device.state
    adapter_cls = resolve_adapter_class(device.vendor, device.firmware)
    caps = sorted(getattr(adapter_cls, "capabilities", {"monitor"}))
    return DeviceResponse(
        id=device.id,
        name=device.name,
        ip=device.ip,
        vendor=device.vendor,
        firmware=device.firmware,
        model_hint=device.model_hint,
        username=device.username,
        enabled=device.enabled,
        group_id=device.group_id,
        group_name=device.group.name if device.group else None,
        created_at=device.created_at,
        online=state.online if state else False,
        current_ssid=state.current_ssid if state else None,
        clients_count=state.clients_count if state else 0,
        drift_detected=state.drift_detected if state else False,
        last_error=state.last_error if state else None,
        last_sync_at=state.last_sync_at if state else None,
        model=(state.model if state and state.model else None) or device.model_hint,
        capabilities=caps,
    )


class DeviceService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.vault = get_vault()

    def list_devices(self) -> list[DeviceResponse]:
        devices = self.db.query(Device).options(
            joinedload(Device.state), joinedload(Device.group)
        ).order_by(Device.name).all()
        return [device_to_response(d) for d in devices]

    def get_device(self, device_id: int) -> Device | None:
        return (
            self.db.query(Device)
            .options(joinedload(Device.state), joinedload(Device.group))
            .filter(Device.id == device_id)
            .first()
        )

    def create_device(self, data: DeviceCreate) -> DeviceResponse:
        device = Device(
            name=data.name,
            ip=data.ip,
            vendor=data.vendor,
            firmware=data.firmware,
            model_hint=data.model_hint,
            username=data.username,
            password_encrypted=self.vault.encrypt(data.password),
            enabled=data.enabled,
            group_id=data.group_id,
        )
        self.db.add(device)
        self.db.flush()
        _ensure_state(self.db, device)
        self.db.commit()
        self.db.refresh(device)
        return device_to_response(device)

    def update_device(self, device_id: int, data: DeviceUpdate) -> DeviceResponse | None:
        device = self.get_device(device_id)
        if not device:
            return None
        if data.name is not None:
            device.name = data.name
        if data.ip is not None:
            device.ip = data.ip
        if data.vendor is not None:
            device.vendor = data.vendor
        if data.firmware is not None:
            device.firmware = data.firmware
        if data.model_hint is not None:
            device.model_hint = data.model_hint
        if data.username is not None:
            device.username = data.username
        if data.password is not None:
            device.password_encrypted = self.vault.encrypt(data.password)
        if data.enabled is not None:
            device.enabled = data.enabled
        if data.group_id is not None:
            device.group_id = data.group_id
        self.db.commit()
        self.db.refresh(device)
        return device_to_response(device)

    def delete_device(self, device_id: int) -> bool:
        device = self.get_device(device_id)
        if not device:
            return False
        self.db.delete(device)
        self.db.commit()
        return True

    async def test_connection(self, device_id: int) -> tuple[bool, str]:
        device = self.get_device(device_id)
        if not device:
            return False, "Device not found"
        adapter = get_adapter_for_device(device)
        try:
            ok = await adapter.test_connection()
            if hasattr(adapter, "close"):
                await adapter.close()
            if ok:
                return True, "Connection successful"
            return False, "Connection failed — check IP, credentials, and vendor"
        except Exception as exc:
            return False, str(exc)

    def record_event(self, device_id: int | None, event_type: EventType, message: str) -> None:
        event = Event(device_id=device_id, type=event_type, message=message)
        self.db.add(event)
        self.db.commit()

    async def list_clients(self, device_id: int) -> list:
        from mesh.schemas.dtos import ClientResponse

        device = self.get_device(device_id)
        if not device:
            return []
        adapter = get_adapter_for_device(device)
        try:
            clients = await adapter.list_clients()
            if hasattr(adapter, "close"):
                await adapter.close()
            return [
                ClientResponse(
                    mac=c.mac,
                    hostname=c.hostname,
                    ip=c.ip,
                    rssi=c.rssi,
                    online=c.online,
                    connected_ap=c.connected_ap,
                )
                for c in clients
            ]
        except Exception:
            return []

    async def list_all_clients(self) -> list[DashboardClientRow]:
        devices = (
            self.db.query(Device)
            .options(joinedload(Device.state))
            .filter(Device.enabled.is_(True))
            .order_by(Device.name)
            .all()
        )
        semaphore = asyncio.Semaphore(5)
        rows: list[DashboardClientRow] = []

        async def _fetch(device: Device) -> list[DashboardClientRow]:
            adapter_cls = resolve_adapter_class(device.vendor, device.firmware)
            if "clients" not in getattr(adapter_cls, "capabilities", set()):
                return []
            state = device.state
            if state and not state.online:
                return []
            async with semaphore:
                clients = await self.list_clients(device.id)
            return [
                DashboardClientRow(
                    device_id=device.id,
                    device_name=device.name,
                    ap_ip=device.ip,
                    mac=c.mac,
                    hostname=c.hostname,
                    client_ip=c.ip,
                    rssi=c.rssi,
                    online=c.online,
                    connected_ap=c.connected_ap,
                )
                for c in clients
            ]

        batches = await asyncio.gather(*[_fetch(d) for d in devices], return_exceptions=True)
        for batch in batches:
            if isinstance(batch, list):
                rows.extend(batch)
        rows.sort(key=lambda r: (r.device_name.lower(), r.hostname or "", r.mac))
        return rows
