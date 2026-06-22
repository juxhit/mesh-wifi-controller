from importlib.metadata import entry_points

from mesh.adapters.base import DeviceAdapter
from mesh.catalog import resolve_adapter_class
from mesh.db.models import Device, Firmware, Vendor
from mesh.schemas.dtos import DeviceCredentials
from mesh.security.vault import get_vault

_ENTRY_CACHE: dict[str, type[DeviceAdapter]] | None = None


def _load_entry_point_adapters() -> dict[str, type[DeviceAdapter]]:
    global _ENTRY_CACHE
    if _ENTRY_CACHE is not None:
        return _ENTRY_CACHE
    mapping: dict[str, type[DeviceAdapter]] = {}
    try:
        for ep in entry_points(group="mesh.adapters"):
            mapping[ep.name] = ep.load()
    except Exception:
        pass
    _ENTRY_CACHE = mapping
    return mapping


def get_adapter_for_device(device: Device) -> DeviceAdapter:
    vault = get_vault()
    credentials = DeviceCredentials(
        ip=device.ip,
        username=device.username,
        password=vault.decrypt(device.password_encrypted),
        vendor=device.vendor,
        firmware=device.firmware,
        model_hint=device.model_hint,
    )
    return get_adapter(credentials)


def get_adapter(credentials: DeviceCredentials) -> DeviceAdapter:
    entries = _load_entry_point_adapters()
    if credentials.firmware and credentials.firmware.value in entries:
        return entries[credentials.firmware.value](credentials)
    if credentials.vendor.value in entries:
        return entries[credentials.vendor.value](credentials)
    adapter_cls = resolve_adapter_class(credentials.vendor, credentials.firmware)
    return adapter_cls(credentials)


def list_supported_vendors() -> list[Vendor]:
    from mesh.catalog import VENDOR_ORDER

    return list(VENDOR_ORDER)


def list_firmware_types() -> list[Firmware]:
    from mesh.catalog import FIRMWARE_ORDER

    return list(FIRMWARE_ORDER)
