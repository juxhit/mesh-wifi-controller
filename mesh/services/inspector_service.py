import json
from datetime import datetime, timezone

from mesh.adapters.registry import get_adapter_for_device
from mesh.config import get_settings
from mesh.db.models import Device, WifiProfile
from mesh.schemas.dtos import ConfigDiffItem, DeviceConfigView, WirelessConfigDTO
from mesh.services.profile_service import ProfileService
from sqlalchemy.orm import Session

from mesh.services.inspector_diff import build_config_diff


class InspectorService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.profile_service = ProfileService(db)
        self.settings = get_settings()

    async def get_device_config(
        self,
        device_id: int,
        profile_id: int | None = None,
        force_refresh: bool = False,
    ) -> DeviceConfigView | None:
        device = self.db.query(Device).filter(Device.id == device_id).first()
        if not device:
            return None

        config: WirelessConfigDTO | None = None
        state = device.state
        if (
            not force_refresh
            and state
            and state.config_snapshot_json
            and state.config_cached_at
        ):
            cached_at = state.config_cached_at
            if cached_at.tzinfo is None:
                cached_at = cached_at.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - cached_at).total_seconds()
            if age < self.settings.mesh_inspector_cache_ttl_seconds:
                config = WirelessConfigDTO.model_validate_json(state.config_snapshot_json)

        if config is None:
            adapter = get_adapter_for_device(device)
            try:
                config = await adapter.get_wireless_config()
                if hasattr(adapter, "close"):
                    await adapter.close()
                if state:
                    state.config_snapshot_json = config.model_dump_json()
                    state.config_cached_at = datetime.now(timezone.utc)
                    self.db.commit()
            except Exception:
                config = WirelessConfigDTO(online=False)

        profile: WifiProfile | None = None
        if profile_id:
            profile = self.profile_service.get_profile(profile_id)
        elif device.state and device.state.applied_profile_id:
            profile = self.profile_service.get_profile(device.state.applied_profile_id)

        diff = build_config_diff(config, profile)
        return DeviceConfigView(
            device_id=device.id,
            device_name=device.name,
            vendor=device.vendor,
            config=config,
            profile_id=profile.id if profile else None,
            profile_name=profile.name if profile else None,
            diff=diff,
        )
