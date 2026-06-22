import pytest

from mesh.config import get_settings
def test_health_no_auth(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_devices_create_form(client):
    import uuid

    suffix = uuid.uuid4().hex[:8]
    resp = client.post(
        "/devices",
        data={
            "name": f"Keenetic-{suffix}",
            "ip": f"192.168.1.{int(suffix[:2], 16) % 200 + 10}",
            "vendor": "keenetic",
            "username": "admin",
            "password": "secret123",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "success=" in resp.headers["location"]


def test_discover_requires_ip_range(client):
    resp = client.post("/discover", data={"ip_start": "", "ip_end": ""})
    assert resp.status_code == 400
    assert "диапазон" in resp.text.lower()


def test_discover_range_scan(client, monkeypatch):
    monkeypatch.setenv("MESH_TESTING", "true")
    from mesh.config import get_settings

    get_settings.cache_clear()
    resp = client.post(
        "/discover",
        data={"ip_start": "127.0.0.1", "ip_end": "127.0.0.1"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/discover/")


def test_groups_api(client):
    import uuid

    name = f"home-{uuid.uuid4().hex[:8]}"
    resp = client.post("/api/groups", json={"name": name, "description": "Main"})
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == name
    listed = client.get("/api/groups").json()
    assert any(g["name"] == name for g in listed)


def test_config_export(client):
    export = client.get("/api/config/export")
    assert export.status_code == 200
    body = export.json()
    assert "profiles" in body
    assert "devices" in body
    assert body["version"] == 1


def test_preview_apply(client, test_key, monkeypatch):
    import uuid

    monkeypatch.setenv("MESH_TESTING", "true")
    monkeypatch.setattr(
        "mesh.services.apply_service.get_adapter_for_device",
        lambda device: _MockAdapter(),
    )
    from mesh.db.session import SessionLocal
    from mesh.db.models import Vendor
    from mesh.schemas.dtos import DeviceCreate, ProfileCreate
    from mesh.services.device_service import DeviceService
    from mesh.services.profile_service import ProfileService

    db = SessionLocal()
    suffix = uuid.uuid4().hex[:8]
    ip_octet = int(suffix[:2], 16) % 200 + 10
    dev = DeviceService(db).create_device(
        DeviceCreate(name=f"R1-{suffix}", ip=f"10.0.0.{ip_octet}", vendor=Vendor.mikrotik, username="a", password="secret123")
    )
    profile = ProfileService(db).create_profile(
        ProfileCreate(name=f"P1-{suffix}", ssid="Net", password="password123")
    )
    db.close()
    resp = client.post(
        "/api/profiles/apply/preview",
        json={"profile_id": profile.id, "device_ids": [dev.id]},
    )
    assert resp.status_code == 200
    preview = resp.json()
    assert preview[0]["target_ssid"] == "Net"


class _MockAdapter:
    async def list_clients(self):
        return []


def test_auth_required_when_password_set(test_key, monkeypatch):
    monkeypatch.setenv("MESH_SECRET_KEY", test_key)
    monkeypatch.setenv("MESH_PANEL_PASSWORD", "secret")
    monkeypatch.setenv("MESH_TESTING", "true")
    from fastapi.testclient import TestClient
    from mesh.config import get_settings
    from mesh.redis_client import reset_memory_store
    from mesh.db.session import init_db

    get_settings.cache_clear()
    reset_memory_store()
    init_db()
    from mesh.main import create_app

    c = TestClient(create_app())
    assert c.get("/api/devices").status_code == 401
    login = c.post("/login", data={"username": "admin", "password": "secret"}, follow_redirects=False)
    assert login.status_code == 303
    assert c.get("/api/devices").status_code == 200
