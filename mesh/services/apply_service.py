import asyncio
from datetime import datetime, timezone

from sqlalchemy.orm import Session, joinedload

from mesh.adapters.registry import get_adapter_for_device
from mesh.config import get_settings
from mesh.db.models import Device, DeviceState, EventType
from mesh.services.device_service import DeviceService, _ensure_state
from mesh.services.group_service import GroupService
from mesh.services.profile_service import ProfileService


class ApplyService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()
        self.device_service = DeviceService(db)
        self.profile_service = ProfileService(db)
        self.group_service = GroupService(db)

    def _resolve_devices(
        self,
        device_ids: list[int] | None = None,
        group_id: int | None = None,
    ) -> list[Device]:
        if group_id is not None:
            ids = self.group_service.get_device_ids_in_group(group_id)
            query = self.db.query(Device).filter(Device.id.in_(ids), Device.enabled.is_(True))
            return query.all()
        query = self.db.query(Device).filter(Device.enabled.is_(True))
        if device_ids:
            query = query.filter(Device.id.in_(device_ids))
        return query.all()

    def _bands_label(self, profile) -> str:
        bands = []
        if profile.band_2g:
            bands.append("2.4GHz")
        if profile.band_5g:
            bands.append("5GHz")
        return ", ".join(bands) or "none"

    def _guest_label(self, profile) -> str | None:
        if not profile.guest_enabled:
            return None
        return f"Guest SSID: {profile.guest_ssid or '(not set)'}"

    def _can_apply(self, device: Device) -> tuple[bool, str]:
        if not device.enabled:
            return False, "Device is disabled"
        if device.last_apply_at:
            last = device.last_apply_at
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            elapsed = (datetime.now(timezone.utc) - last).total_seconds()
            if elapsed < self.settings.mesh_apply_cooldown_seconds:
                remaining = int(self.settings.mesh_apply_cooldown_seconds - elapsed)
                return False, f"Apply cooldown active — wait {remaining}s"
        return True, ""

    async def preview_profile(
        self,
        profile_id: int,
        device_ids: list[int] | None = None,
        group_id: int | None = None,
    ):
        from mesh.schemas.dtos import ApplyPreviewItem

        profile = self.profile_service.get_profile(profile_id)
        if not profile:
            return []

        devices = self._resolve_devices(device_ids, group_id)
        items: list[ApplyPreviewItem] = []

        for device in devices:
            can, reason = self._can_apply(device)
            state = device.state
            current = state.current_ssid if state else None
            items.append(
                ApplyPreviewItem(
                    device_id=device.id,
                    device_name=device.name,
                    vendor=device.vendor,
                    online=bool(state and state.online),
                    current_ssid=current,
                    target_ssid=profile.ssid,
                    guest_change=self._guest_label(profile),
                    bands=self._bands_label(profile),
                    can_apply=can,
                    reason=reason or None,
                )
            )
        return items

    async def apply_to_device(self, device: Device, profile_id: int, dry_run: bool = False):
        from mesh.schemas.dtos import ApplyDeviceResult

        can, reason = self._can_apply(device)
        if not can:
            return ApplyDeviceResult(device_id=device.id, device_name=device.name, success=False, message=reason)

        profile = self.profile_service.get_profile(profile_id)
        if not profile:
            return ApplyDeviceResult(device_id=device.id, device_name=device.name, success=False, message="Profile not found")

        if dry_run:
            state = device.state
            current = state.current_ssid if state else None
            msg = f"Would change SSID '{current or '—'}' → '{profile.ssid}' on {self._bands_label(profile)}"
            if profile.guest_enabled:
                msg += f"; guest: {profile.guest_ssid}"
            return ApplyDeviceResult(device_id=device.id, device_name=device.name, success=True, message=msg)

        dto = self.profile_service.profile_to_dto(profile)
        adapter = get_adapter_for_device(device)
        try:
            result = await adapter.apply_profile(dto)
            if hasattr(adapter, "close"):
                await adapter.close()

            state = _ensure_state(self.db, device)
            if result.success:
                device.last_apply_at = datetime.now(timezone.utc)
                state.applied_profile_id = profile_id
                state.current_ssid = profile.ssid
                state.drift_detected = False
                state.last_error = None
                self.device_service.record_event(device.id, EventType.apply_ok, result.message)
            else:
                state.last_error = result.message
                self.device_service.record_event(device.id, EventType.apply_fail, result.message)

            self.db.commit()
            return ApplyDeviceResult(
                device_id=device.id,
                device_name=device.name,
                success=result.success,
                message=result.message,
            )
        except Exception as exc:
            state = _ensure_state(self.db, device)
            state.last_error = str(exc)
            self.device_service.record_event(device.id, EventType.apply_fail, str(exc))
            self.db.commit()
            return ApplyDeviceResult(device_id=device.id, device_name=device.name, success=False, message=str(exc))

    async def apply_profile(
        self,
        profile_id: int,
        device_ids: list[int] | None = None,
        group_id: int | None = None,
        dry_run: bool = False,
    ):
        from mesh.schemas.dtos import ApplyDeviceResult

        devices = self._resolve_devices(device_ids, group_id)
        if not devices:
            return []

        semaphore = asyncio.Semaphore(5)

        async def _apply_one(device: Device) -> ApplyDeviceResult:
            async with semaphore:
                return await self.apply_to_device(device, profile_id, dry_run=dry_run)

        return await asyncio.gather(*[_apply_one(d) for d in devices])

    async def apply_batch(
        self,
        profile_id: int,
        device_ids: list[int] | None = None,
        group_id: int | None = None,
    ):
        from mesh.schemas.dtos import ApplyDeviceResult

        devices = self._resolve_devices(device_ids, group_id)
        if not devices:
            return

        semaphore = asyncio.Semaphore(5)

        async def _apply_one(device: Device) -> ApplyDeviceResult:
            async with semaphore:
                return await self.apply_to_device(device, profile_id)

        tasks = [asyncio.create_task(_apply_one(d)) for d in devices]
        for task in asyncio.as_completed(tasks):
            yield await task
