from mesh.adapters.asus import AsusAdapter
from mesh.adapters.generic import GenericAdapter
from mesh.adapters.keenetic import KeeneticAdapter
from mesh.adapters.mikrotik import MikrotikAdapter
from mesh.adapters.openwrt import OpenWrtAdapter
from mesh.catalog import (
    compatible_firmwares,
    default_firmware_for_vendor,
    detect_firmware_from_text,
    resolve_adapter_class,
)
from mesh.db.models import Firmware, Vendor


def test_vendor_labels_complete():
    from mesh.catalog import VENDOR_LABELS, VENDOR_ORDER

    assert len(VENDOR_ORDER) == 11
    for vendor in VENDOR_ORDER:
        assert vendor in VENDOR_LABELS


def test_firmware_labels_complete():
    from mesh.catalog import FIRMWARE_LABELS, FIRMWARE_ORDER

    assert len(FIRMWARE_ORDER) == 7
    for firmware in FIRMWARE_ORDER:
        assert firmware in FIRMWARE_LABELS


def test_default_firmware():
    assert default_firmware_for_vendor(Vendor.mikrotik) == Firmware.routeros
    assert default_firmware_for_vendor(Vendor.keenetic) == Firmware.keenetic_os
    assert default_firmware_for_vendor(Vendor.tplink) is None


def test_resolve_adapter_by_firmware():
    assert resolve_adapter_class(Vendor.tplink, Firmware.openwrt) is OpenWrtAdapter
    assert resolve_adapter_class(Vendor.asus, Firmware.merlin) is AsusAdapter
    assert resolve_adapter_class(Vendor.mikrotik, Firmware.routeros) is MikrotikAdapter
    assert resolve_adapter_class(Vendor.xiaomi, None) is GenericAdapter


def test_detect_firmware_from_text():
    assert detect_firmware_from_text("Welcome to OpenWrt LuCI") == Firmware.openwrt
    assert detect_firmware_from_text("ASUSWRT-Merlin") == Firmware.merlin
    assert detect_firmware_from_text("MikroTik RouterOS") == Firmware.routeros


def test_compatible_firmwares_asus():
    options = compatible_firmwares(Vendor.asus)
    assert Firmware.asuswrt in options
    assert Firmware.merlin in options
    assert Firmware.openwrt in options
