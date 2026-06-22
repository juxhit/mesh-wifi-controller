import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from mesh.db.models import Device, DeviceGroup, Firmware, Vendor, WifiProfile
from mesh.schemas.dtos import DeviceCreate, GroupCreate, ProfileCreate
from mesh.security.vault import get_vault
from mesh.services.device_service import DeviceService
from mesh.services.group_service import GroupService
from mesh.services.profile_service import ProfileService


class ConfigService:
    EXPORT_VERSION = 1

    def __init__(self, db: Session) -> None:
        self.db = db
        self.vault = get_vault()

    def export_config(self, include_secrets: bool = False) -> dict:
        groups = self.db.query(DeviceGroup).order_by(DeviceGroup.name).all()
        devices = self.db.query(Device).order_by(Device.name).all()
        profiles = self.db.query(WifiProfile).order_by(WifiProfile.name).all()

        group_rows = [
            {"name": g.name, "description": g.description}
            for g in groups
        ]
        device_rows = []
        for d in devices:
            row = {
                "name": d.name,
                "ip": d.ip,
                "vendor": d.vendor.value,
                "firmware": d.firmware.value if d.firmware else None,
                "model_hint": d.model_hint,
                "group_name": d.group.name if d.group else None,
                "username": d.username,
                "enabled": d.enabled,
            }
            if include_secrets:
                row["password"] = self.vault.decrypt(d.password_encrypted)
            device_rows.append(row)

        profile_rows = []
        for p in profiles:
            row = {
                "name": p.name,
                "ssid": p.ssid,
                "band_2g": p.band_2g,
                "band_5g": p.band_5g,
                "security": p.security.value,
                "is_default": p.is_default,
                "guest_enabled": p.guest_enabled,
                "guest_ssid": p.guest_ssid,
            }
            if include_secrets:
                row["password"] = self.vault.decrypt(p.password_encrypted)
                if p.guest_password_encrypted:
                    row["guest_password"] = self.vault.decrypt(p.guest_password_encrypted)
            profile_rows.append(row)

        return {
            "version": self.EXPORT_VERSION,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "groups": group_rows,
            "devices": device_rows,
            "profiles": profile_rows,
        }

    def import_config(self, data: dict, include_secrets: bool = True) -> dict:
        if data.get("version") != self.EXPORT_VERSION:
            raise ValueError("Unsupported export version")

        group_service = GroupService(self.db)
        device_service = DeviceService(self.db)
        profile_service = ProfileService(self.db)

        group_map: dict[str, int] = {}
        for g in data.get("groups", []):
            existing = self.db.query(DeviceGroup).filter(DeviceGroup.name == g["name"]).first()
            if existing:
                group_map[g["name"]] = existing.id
            else:
                created = group_service.create_group(
                    GroupCreate(name=g["name"], description=g.get("description"))
                )
                group_map[g["name"]] = created.id

        devices_imported = 0
        for d in data.get("devices", []):
            if self.db.query(Device).filter(Device.ip == d["ip"]).first():
                continue
            if not include_secrets or "password" not in d:
                continue
            group_id = group_map.get(d.get("group_name")) if d.get("group_name") else None
            device_service.create_device(
                DeviceCreate(
                    name=d["name"],
                    ip=d["ip"],
                    vendor=Vendor(d["vendor"]),
                    firmware=Firmware(d["firmware"]) if d.get("firmware") else None,
                    model_hint=d.get("model_hint"),
                    username=d["username"],
                    password=d["password"],
                    enabled=d.get("enabled", True),
                    group_id=group_id,
                )
            )
            devices_imported += 1

        profiles_imported = 0
        for p in data.get("profiles", []):
            if self.db.query(WifiProfile).filter(WifiProfile.name == p["name"]).first():
                continue
            if not include_secrets or "password" not in p:
                continue
            from mesh.db.models import SecurityType

            profile_service.create_profile(
                ProfileCreate(
                    name=p["name"],
                    ssid=p["ssid"],
                    password=p["password"],
                    band_2g=p.get("band_2g", True),
                    band_5g=p.get("band_5g", True),
                    security=SecurityType(p.get("security", "wpa2")),
                    is_default=p.get("is_default", False),
                    guest_enabled=p.get("guest_enabled", False),
                    guest_ssid=p.get("guest_ssid"),
                    guest_password=p.get("guest_password"),
                )
            )
            profiles_imported += 1

        return {
            "groups": len(group_map),
            "devices_imported": devices_imported,
            "profiles_imported": profiles_imported,
        }

    def export_json(self, include_secrets: bool = False) -> str:
        return json.dumps(self.export_config(include_secrets=include_secrets), indent=2, ensure_ascii=False)
