from mesh.catalog import FIRMWARE_ORDER, VENDOR_ORDER, compatible_firmwares, firmware_label, vendor_label
from mesh.db.models import Firmware, Vendor
from mesh.catalog import default_firmware_for_vendor


def catalog_context() -> dict:
    return {
        "vendors": [{"value": v.value, "label": vendor_label(v)} for v in VENDOR_ORDER],
        "firmwares": [{"value": f.value, "label": firmware_label(f)} for f in FIRMWARE_ORDER],
        "vendor_firmware_map": {
            v.value: [f.value for f in compatible_firmwares(v)] for v in VENDOR_ORDER
        },
        "vendor_labels": {v.value: vendor_label(v) for v in VENDOR_ORDER},
        "firmware_labels": {f.value: firmware_label(f) for f in FIRMWARE_ORDER},
    }


def parse_firmware(vendor: Vendor, firmware: str) -> Firmware | None:
    if firmware:
        return Firmware(firmware)
    return default_firmware_for_vendor(vendor)
