"""Vendor and firmware catalog with adapter resolution."""

from mesh.adapters.asus import AsusAdapter
from mesh.adapters.base import DeviceAdapter
from mesh.adapters.dlink import DlinkAdapter
from mesh.adapters.generic import GenericAdapter
from mesh.adapters.keenetic import KeeneticAdapter
from mesh.adapters.mikrotik import MikrotikAdapter
from mesh.adapters.openwrt import OpenWrtAdapter
from mesh.adapters.tplink import TplinkAdapter
from mesh.db.models import Firmware, Vendor

VENDOR_LABELS: dict[Vendor, str] = {
    Vendor.tplink: "TP-Link",
    Vendor.asus: "ASUS",
    Vendor.keenetic: "Keenetic",
    Vendor.xiaomi: "Xiaomi",
    Vendor.huawei: "Huawei",
    Vendor.honor: "Honor",
    Vendor.mikrotik: "MikroTik",
    Vendor.tenda: "Tenda",
    Vendor.cudy: "Cudy",
    Vendor.cisco: "Cisco",
    Vendor.dlink: "D-Link",
}

FIRMWARE_LABELS: dict[Firmware, str] = {
    Firmware.keenetic_os: "KeeneticOS",
    Firmware.openwrt: "OpenWrt",
    Firmware.dd_wrt: "DD-WRT",
    Firmware.asuswrt: "ASUSWRT",
    Firmware.tomato: "Tomato",
    Firmware.routeros: "RouterOS",
    Firmware.merlin: "Merlin",
}

VENDOR_ORDER: list[Vendor] = [
    Vendor.tplink,
    Vendor.asus,
    Vendor.keenetic,
    Vendor.xiaomi,
    Vendor.huawei,
    Vendor.honor,
    Vendor.mikrotik,
    Vendor.tenda,
    Vendor.cudy,
    Vendor.cisco,
    Vendor.dlink,
]

FIRMWARE_ORDER: list[Firmware] = [
    Firmware.keenetic_os,
    Firmware.openwrt,
    Firmware.dd_wrt,
    Firmware.asuswrt,
    Firmware.tomato,
    Firmware.routeros,
    Firmware.merlin,
]

DEFAULT_FIRMWARE: dict[Vendor, Firmware] = {
    Vendor.mikrotik: Firmware.routeros,
    Vendor.keenetic: Firmware.keenetic_os,
    Vendor.asus: Firmware.asuswrt,
}

VENDOR_FIRMWARE_COMPAT: dict[Vendor, list[Firmware]] = {
    Vendor.tplink: [Firmware.openwrt, Firmware.dd_wrt, Firmware.tomato],
    Vendor.asus: [Firmware.asuswrt, Firmware.merlin, Firmware.openwrt, Firmware.dd_wrt, Firmware.tomato],
    Vendor.keenetic: [Firmware.keenetic_os],
    Vendor.xiaomi: [Firmware.openwrt],
    Vendor.huawei: [Firmware.openwrt],
    Vendor.honor: [Firmware.openwrt],
    Vendor.mikrotik: [Firmware.routeros],
    Vendor.tenda: [Firmware.openwrt, Firmware.dd_wrt],
    Vendor.cudy: [Firmware.openwrt],
    Vendor.cisco: [Firmware.openwrt, Firmware.dd_wrt],
    Vendor.dlink: [Firmware.openwrt, Firmware.dd_wrt],
}

FIRMWARE_ADAPTERS: dict[Firmware, type[DeviceAdapter]] = {
    Firmware.routeros: MikrotikAdapter,
    Firmware.keenetic_os: KeeneticAdapter,
    Firmware.asuswrt: AsusAdapter,
    Firmware.merlin: AsusAdapter,
    Firmware.openwrt: OpenWrtAdapter,
    Firmware.dd_wrt: GenericAdapter,
    Firmware.tomato: GenericAdapter,
}

VENDOR_ADAPTERS: dict[Vendor, type[DeviceAdapter]] = {
    Vendor.mikrotik: MikrotikAdapter,
    Vendor.keenetic: KeeneticAdapter,
    Vendor.asus: AsusAdapter,
    Vendor.tplink: TplinkAdapter,
    Vendor.dlink: DlinkAdapter,
}


def vendor_label(vendor: Vendor) -> str:
    return VENDOR_LABELS.get(vendor, vendor.value)


def firmware_label(firmware: Firmware) -> str:
    return FIRMWARE_LABELS.get(firmware, firmware.value)


def default_firmware_for_vendor(vendor: Vendor) -> Firmware | None:
    return DEFAULT_FIRMWARE.get(vendor)


def compatible_firmwares(vendor: Vendor) -> list[Firmware]:
    defaults = DEFAULT_FIRMWARE.get(vendor)
    options = list(VENDOR_FIRMWARE_COMPAT.get(vendor, []))
    if defaults and defaults not in options:
        options.insert(0, defaults)
    return options


def resolve_adapter_class(vendor: Vendor, firmware: Firmware | None = None) -> type[DeviceAdapter]:
    if firmware and firmware in FIRMWARE_ADAPTERS:
        return FIRMWARE_ADAPTERS[firmware]
    if vendor in VENDOR_ADAPTERS:
        return VENDOR_ADAPTERS[vendor]
    return GenericAdapter


def detect_firmware_from_text(text: str) -> Firmware | None:
    lowered = text.lower()
    if "keenetic" in lowered or "ndm" in lowered:
        return Firmware.keenetic_os
    if "routeros" in lowered or "mikrotik" in lowered:
        return Firmware.routeros
    if "asuswrt-merlin" in lowered or "merlin" in lowered:
        return Firmware.merlin
    if "asuswrt" in lowered or "asus wrt" in lowered:
        return Firmware.asuswrt
    if "openwrt" in lowered or "luci" in lowered:
        return Firmware.openwrt
    if "dd-wrt" in lowered or "ddwrt" in lowered:
        return Firmware.dd_wrt
    if "tomato" in lowered:
        return Firmware.tomato
    return None
