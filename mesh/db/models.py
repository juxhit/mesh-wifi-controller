import enum
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Vendor(str, enum.Enum):
    tplink = "tplink"
    asus = "asus"
    keenetic = "keenetic"
    xiaomi = "xiaomi"
    huawei = "huawei"
    honor = "honor"
    mikrotik = "mikrotik"
    tenda = "tenda"
    cudy = "cudy"
    cisco = "cisco"
    dlink = "dlink"


class Firmware(str, enum.Enum):
    keenetic_os = "keenetic_os"
    openwrt = "openwrt"
    dd_wrt = "dd_wrt"
    asuswrt = "asuswrt"
    tomato = "tomato"
    routeros = "routeros"
    merlin = "merlin"


class SecurityType(str, enum.Enum):
    wpa2 = "wpa2"
    wpa3 = "wpa3"


class EventType(str, enum.Enum):
    apply_ok = "apply_ok"
    apply_fail = "apply_fail"
    offline = "offline"
    drift = "drift"
    sync_ok = "sync_ok"


class DeviceGroup(Base):
    __tablename__ = "device_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    devices: Mapped[list["Device"]] = relationship(back_populates="group")


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    ip: Mapped[str] = mapped_column(String(45), nullable=False)
    vendor: Mapped[Vendor] = mapped_column(Enum(Vendor), nullable=False)
    firmware: Mapped[Firmware | None] = mapped_column(Enum(Firmware), nullable=True)
    model_hint: Mapped[str | None] = mapped_column(String(128), nullable=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("device_groups.id", ondelete="SET NULL"), nullable=True)
    username: Mapped[str] = mapped_column(String(128), nullable=False)
    password_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_apply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    group: Mapped["DeviceGroup | None"] = relationship(back_populates="devices")
    state: Mapped["DeviceState"] = relationship(back_populates="device", uselist=False, cascade="all, delete-orphan")
    events: Mapped[list["Event"]] = relationship(back_populates="device", cascade="all, delete-orphan")


class WifiProfile(Base):
    __tablename__ = "wifi_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    ssid: Mapped[str] = mapped_column(String(32), nullable=False)
    password_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    band_2g: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    band_5g: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    security: Mapped[SecurityType] = mapped_column(Enum(SecurityType), default=SecurityType.wpa2)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    guest_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    guest_ssid: Mapped[str | None] = mapped_column(String(32), nullable=True)
    guest_password_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DeviceState(Base):
    __tablename__ = "device_states"

    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    online: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    current_ssid: Mapped[str | None] = mapped_column(String(32), nullable=True)
    clients_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    applied_profile_id: Mapped[int | None] = mapped_column(ForeignKey("wifi_profiles.id"), nullable=True)
    drift_detected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    config_snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_cached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    device: Mapped[Device] = relationship(back_populates="state")
    applied_profile: Mapped[WifiProfile | None] = relationship()


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    type: Mapped[EventType] = mapped_column(Enum(EventType), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    device: Mapped[Device | None] = relationship(back_populates="events")
