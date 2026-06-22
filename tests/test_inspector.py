import pytest

from mesh.db.models import SecurityType, Vendor
from mesh.schemas.dtos import BandConfigDTO, GuestConfigDTO, WirelessConfigDTO
from mesh.services.fingerprint import (
    DeviceFingerprint,
    fingerprint_from_hostname,
    merge_fingerprints,
    _match_model,
)
from mesh.services.inspector_diff import build_config_diff


def test_fingerprint_hostname_keenetic():
    fp = fingerprint_from_hostname("Keenetic-Giga-AB12")
    assert fp is not None
    assert fp.vendor == Vendor.keenetic


def test_fingerprint_model_asus():
    fp = _match_model("ASUS Wireless Router RT-AX86U")
    assert fp is not None
    assert fp.vendor == Vendor.asus
    assert "rt-ax86u" in (fp.model or "").lower()


def test_fingerprint_model_tplink():
    fp = _match_model("TP-Link Archer AX50")
    assert fp is not None
    assert fp.vendor == Vendor.tplink


def test_merge_fingerprints_prefers_high_confidence():
    low = DeviceFingerprint(vendor=Vendor.asus, confidence="low", device_type="router")
    high = DeviceFingerprint(vendor=Vendor.mikrotik, confidence="high", device_type="router", model="hAP")
    merged = merge_fingerprints(low, high)
    assert merged.vendor == Vendor.mikrotik
    assert merged.model == "hAP"


def test_build_config_diff_matches():
    config = WirelessConfigDTO(
        online=True,
        bands=[
            BandConfigDTO(name="wlan1", band="2.4GHz", ssid="HomeNet", security="wpa2", enabled=True),
            BandConfigDTO(name="wlan2", band="5GHz", ssid="HomeNet", security="wpa2", enabled=True),
        ],
        guest=GuestConfigDTO(ssid="GuestNet", security="wpa2", enabled=True),
    )

    class FakeProfile:
        ssid = "HomeNet"
        guest_enabled = True
        guest_ssid = "GuestNet"
        band_2g = True
        band_5g = True
        security = SecurityType.wpa2

    diff = build_config_diff(config, FakeProfile())
    assert all(row.matches for row in diff)


def test_build_config_diff_mismatch():
    config = WirelessConfigDTO(
        online=True,
        bands=[BandConfigDTO(name="wlan1", band="2.4GHz", ssid="OldName", security="wpa2", enabled=True)],
    )

    class FakeProfile:
        ssid = "NewName"
        guest_enabled = False
        guest_ssid = None
        band_2g = True
        band_5g = False
        security = SecurityType.wpa2

    diff = build_config_diff(config, FakeProfile())
    ssid_row = next(r for r in diff if r.field == "SSID (main)")
    assert not ssid_row.matches


def test_device_config_api(client, test_key, monkeypatch):
    import uuid

    from mesh.db.models import Vendor
    from mesh.db.session import SessionLocal
    from mesh.schemas.dtos import DeviceCreate, ProfileCreate, WirelessConfigDTO, BandConfigDTO
    from mesh.services.device_service import DeviceService
    from mesh.services.profile_service import ProfileService

    class _MockAdapter:
        async def get_wireless_config(self):
            return WirelessConfigDTO(
                online=True,
                model="hAP ac2",
                bands=[BandConfigDTO(name="wlan1", band="2.4GHz", ssid="TestSSID", security="wpa2", enabled=True)],
            )

        async def close(self):
            pass

    monkeypatch.setattr(
        "mesh.services.inspector_service.get_adapter_for_device",
        lambda device: _MockAdapter(),
    )

    db = SessionLocal()
    suffix = uuid.uuid4().hex[:8]
    ip_octet = int(suffix[:2], 16) % 200 + 10
    dev = DeviceService(db).create_device(
        DeviceCreate(name=f"R-{suffix}", ip=f"10.1.0.{ip_octet}", vendor=Vendor.mikrotik, username="a", password="secret123")
    )
    profile = ProfileService(db).create_profile(
        ProfileCreate(name=f"P-{suffix}", ssid="TestSSID", password="password123")
    )
    db.close()

    resp = client.get(f"/api/devices/{dev.id}/config", params={"profile_id": profile.id})
    assert resp.status_code == 200
    body = resp.json()
    assert body["device_id"] == dev.id
    assert body["config"]["model"] == "hAP ac2"
    assert any(row["matches"] for row in body["diff"] if row["field"] == "SSID (main)")
