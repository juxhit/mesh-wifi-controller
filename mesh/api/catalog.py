from mesh.catalog import (
    FIRMWARE_ORDER,
    VENDOR_ORDER,
    compatible_firmwares,
    firmware_label,
    vendor_label,
)
from mesh.db.models import Firmware, Vendor
from fastapi import APIRouter

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


@router.get("")
def get_catalog():
    return {
        "vendors": [{"value": v.value, "label": vendor_label(v)} for v in VENDOR_ORDER],
        "firmwares": [{"value": f.value, "label": firmware_label(f)} for f in FIRMWARE_ORDER],
        "compatibility": {
            v.value: [f.value for f in compatible_firmwares(v)] for v in VENDOR_ORDER
        },
        "defaults": {
            Vendor.mikrotik.value: Firmware.routeros.value,
            Vendor.keenetic.value: Firmware.keenetic_os.value,
            Vendor.asus.value: Firmware.asuswrt.value,
        },
    }
