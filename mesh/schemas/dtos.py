import ipaddress
import re
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator, model_validator

from mesh.db.models import EventType, Firmware, SecurityType, Vendor


class WifiProfileDTO(BaseModel):
    ssid: str
    password: str
    band_2g: bool = True
    band_5g: bool = True
    security: SecurityType = SecurityType.wpa2
    guest_enabled: bool = False
    guest_ssid: str | None = None
    guest_password: str | None = None


class WirelessStatus(BaseModel):
    online: bool = True
    current_ssid: str | None = None
    clients_count: int = 0
    model: str | None = None
    firmware: str | None = None


class BandConfigDTO(BaseModel):
    name: str
    band: str
    ssid: str | None = None
    security: str | None = None
    channel: str | None = None
    tx_power: str | None = None
    enabled: bool = True


class GuestConfigDTO(BaseModel):
    ssid: str | None = None
    security: str | None = None
    enabled: bool = False


class WirelessConfigDTO(BaseModel):
    online: bool = True
    identity: str | None = None
    model: str | None = None
    firmware: str | None = None
    uptime: str | None = None
    bands: list[BandConfigDTO] = []
    guest: GuestConfigDTO | None = None
    clients_count: int = 0


class ConfigDiffItem(BaseModel):
    field: str
    on_device: str | None
    in_profile: str | None
    matches: bool


class DeviceConfigView(BaseModel):
    device_id: int
    device_name: str
    vendor: Vendor
    config: WirelessConfigDTO
    profile_id: int | None = None
    profile_name: str | None = None
    diff: list[ConfigDiffItem] = []


class ApplyResult(BaseModel):
    success: bool
    message: str


class ClientInfo(BaseModel):
    mac: str
    hostname: str | None = None
    ip: str | None = None
    rssi: int | None = None
    online: bool = True
    connected_ap: str | None = None


class DeviceCredentials(BaseModel):
    ip: str
    username: str
    password: str
    vendor: Vendor
    firmware: Firmware | None = None
    model_hint: str | None = None


class DeviceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    ip: str
    vendor: Vendor
    firmware: Firmware | None = None
    model_hint: str | None = None
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1)
    enabled: bool = True
    group_id: int | None = None

    @field_validator("ip")
    @classmethod
    def validate_ip(cls, v: str) -> str:
        ipaddress.ip_address(v)
        return v


class DeviceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    ip: str | None = None
    vendor: Vendor | None = None
    firmware: Firmware | None = None
    model_hint: str | None = None
    username: str | None = Field(default=None, min_length=1, max_length=128)
    password: str | None = Field(default=None, min_length=1)
    enabled: bool | None = None
    group_id: int | None = None

    @field_validator("ip")
    @classmethod
    def validate_ip(cls, v: str | None) -> str | None:
        if v is not None:
            ipaddress.ip_address(v)
        return v


class DeviceResponse(BaseModel):
    id: int
    name: str
    ip: str
    vendor: Vendor
    firmware: Firmware | None = None
    model_hint: str | None
    username: str
    enabled: bool
    group_id: int | None = None
    group_name: str | None = None
    created_at: datetime
    online: bool = False
    current_ssid: str | None = None
    clients_count: int = 0
    drift_detected: bool = False
    last_error: str | None = None
    last_sync_at: datetime | None = None
    model: str | None = None
    capabilities: list[str] = []

    model_config = {"from_attributes": True}


class ProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    ssid: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=8, max_length=63)
    band_2g: bool = True
    band_5g: bool = True
    security: SecurityType = SecurityType.wpa2
    is_default: bool = False
    guest_enabled: bool = False
    guest_ssid: str | None = Field(default=None, max_length=32)
    guest_password: str | None = Field(default=None, min_length=8, max_length=63)

    @field_validator("ssid")
    @classmethod
    def validate_ssid(cls, v: str) -> str:
        if not re.match(r"^[\w .\-]+$", v):
            raise ValueError("SSID contains invalid characters")
        return v

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("WPA password must be at least 8 characters")
        return v

    @model_validator(mode="after")
    def validate_guest(self):
        if self.guest_enabled:
            if not self.guest_ssid:
                raise ValueError("Guest SSID required when guest Wi-Fi is enabled")
            if not self.guest_password or len(self.guest_password) < 8:
                raise ValueError("Guest password must be at least 8 characters")
        return self


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    ssid: str | None = Field(default=None, min_length=1, max_length=32)
    password: str | None = Field(default=None, min_length=8, max_length=63)
    band_2g: bool | None = None
    band_5g: bool | None = None
    security: SecurityType | None = None
    is_default: bool | None = None
    guest_enabled: bool | None = None
    guest_ssid: str | None = Field(default=None, max_length=32)
    guest_password: str | None = Field(default=None, min_length=8, max_length=63)

    @field_validator("ssid")
    @classmethod
    def validate_ssid(cls, v: str | None) -> str | None:
        if v is not None and not re.match(r"^[\w .\-]+$", v):
            raise ValueError("SSID contains invalid characters")
        return v


class ProfileResponse(BaseModel):
    id: int
    name: str
    ssid: str
    band_2g: bool
    band_5g: bool
    security: SecurityType
    is_default: bool
    guest_enabled: bool
    guest_ssid: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ApplyRequest(BaseModel):
    profile_id: int
    device_ids: list[int] | None = None
    group_id: int | None = None
    dry_run: bool = False


class ApplyPreviewItem(BaseModel):
    device_id: int
    device_name: str
    vendor: Vendor
    online: bool = False
    current_ssid: str | None
    target_ssid: str
    guest_change: str | None = None
    bands: str
    can_apply: bool
    reason: str | None = None


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=256)


class GroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=256)


class GroupResponse(BaseModel):
    id: int
    name: str
    description: str | None
    device_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


class ClientResponse(BaseModel):
    mac: str
    hostname: str | None = None
    ip: str | None = None
    rssi: int | None = None
    online: bool = True
    connected_ap: str | None = None


class DashboardClientRow(BaseModel):
    device_id: int
    device_name: str
    ap_ip: str
    mac: str
    hostname: str | None = None
    client_ip: str | None = None
    rssi: int | None = None
    online: bool = True
    connected_ap: str | None = None


class DeviceClientsResponse(BaseModel):
    device_id: int
    device_name: str
    clients: list[ClientResponse]


class ApplyDeviceResult(BaseModel):
    device_id: int
    device_name: str
    success: bool
    message: str


class EventResponse(BaseModel):
    id: int
    device_id: int | None
    device_name: str | None
    type: EventType
    message: str
    created_at: datetime

    model_config = {"from_attributes": True}


class DashboardStats(BaseModel):
    total_devices: int
    online_devices: int
    offline_devices: int
    drift_devices: int
    total_profiles: int


class DiscoveredDevice(BaseModel):
    ip: str
    hostname: str | None = None
    vendor: Vendor | None = None
    firmware: Firmware | None = None
    vendor_confidence: str = "unknown"
    device_type: str = "unknown"
    model: str | None = None
    product_name: str | None = None
    open_ports: list[int] = []
    model_hint: str | None = None
    already_registered: bool = False


class DiscoveryScanRequest(BaseModel):
    scan_mode: str = "range"
    subnet: str | None = None
    custom_subnet: str | None = None
    ip_start: str | None = None
    ip_end: str | None = None


class DiscoveryScanResponse(BaseModel):
    subnets: list[str]
    devices: list[DiscoveredDevice]
    scanned_hosts: int
    duration_seconds: float
