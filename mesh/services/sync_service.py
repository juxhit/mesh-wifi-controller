import asyncio
from datetime import datetime, timezone
from typing import AsyncIterator

from sqlalchemy.orm import Session, joinedload

from mesh.adapters.registry import get_adapter_for_device
from mesh.config import get_settings
from mesh.db.models import Device, DeviceState, EventType, WifiProfile
from mesh.services.circuit_breaker import CircuitBreaker
from mesh.services.device_service import DeviceService, _ensure_state


class SyncService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.device_service = DeviceService(db)
        self.settings = get_settings()

    async def sync_device(self, device: Device) -> None:
        breaker = CircuitBreaker(device.id)
        if await breaker.is_open():
            return

        state = _ensure_state(self.db, device)
        if not device.enabled:
            return

        adapter = get_adapter_for_device(device)
        try:
            status = await adapter.get_wireless_status()
            if hasattr(adapter, "close"):
                await adapter.close()

            was_online = state.online
            state.online = status.online
            state.current_ssid = status.current_ssid
            state.clients_count = status.clients_count
            if status.model:
                state.model = status.model
            state.last_sync_at = datetime.now(timezone.utc)
            state.last_error = None if status.online else "Device unreachable"

            if not status.online and was_online:
                self.device_service.record_event(device.id, EventType.offline, f"Device {device.name} went offline")

            applied_profile: WifiProfile | None = None
            if state.applied_profile_id:
                applied_profile = (
                    self.db.query(WifiProfile).filter(WifiProfile.id == state.applied_profile_id).first()
                )

            if applied_profile and status.current_ssid and status.current_ssid != applied_profile.ssid:
                if not state.drift_detected:
                    self.device_service.record_event(
                        device.id,
                        EventType.drift,
                        f"SSID drift: expected '{applied_profile.ssid}', got '{status.current_ssid}'",
                    )
                state.drift_detected = True
            else:
                state.drift_detected = False

            self.db.commit()
            await breaker.record_success()
        except Exception as exc:
            state.online = False
            state.last_error = str(exc)
            state.last_sync_at = datetime.now(timezone.utc)
            self.db.commit()
            await breaker.record_failure()

    async def sync_all(self) -> int:
        devices = (
            self.db.query(Device)
            .options(joinedload(Device.state))
            .filter(Device.enabled.is_(True))
            .all()
        )
        semaphore = asyncio.Semaphore(self.settings.mesh_sync_concurrency)

        async def _sync_one(device: Device) -> None:
            async with semaphore:
                await self.sync_device(device)

        await asyncio.gather(*[_sync_one(d) for d in devices], return_exceptions=True)
        return len(devices)
