import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from mesh.db.models import Base, Device, DeviceState, Vendor
from mesh.schemas.dtos import ApplyResult, DeviceCreate, ProfileCreate, WifiProfileDTO, WirelessStatus
from mesh.security.vault import CredentialVault
from mesh.services.apply_service import ApplyService
from mesh.services.device_service import DeviceService
from mesh.services.profile_service import ProfileService
from mesh.services.sync_service import SyncService


@pytest.fixture
def test_key():
    from cryptography.fernet import Fernet

    return Fernet.generate_key().decode()


@pytest.fixture
def db(test_key, monkeypatch):
    monkeypatch.setenv("MESH_SECRET_KEY", test_key)
    monkeypatch.setenv("MESH_TESTING", "true")
    from mesh.config import get_settings
    from mesh.redis_client import reset_memory_store

    get_settings.cache_clear()
    reset_memory_store()

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()
    get_settings.cache_clear()


@pytest.fixture
def device_service(db):
    return DeviceService(db)


@pytest.fixture
def profile_service(db):
    return ProfileService(db)


class MockAdapter:
    def __init__(self, credentials):
        self.credentials = credentials
        self.applied = []

    async def test_connection(self) -> bool:
        return True

    async def get_wireless_status(self) -> WirelessStatus:
        return WirelessStatus(online=True, current_ssid="TestNet", clients_count=2)

    async def apply_profile(self, profile: WifiProfileDTO) -> ApplyResult:
        self.applied.append(profile.ssid)
        return ApplyResult(success=True, message="mock applied")


@pytest.fixture
def mock_adapter(monkeypatch):
    monkeypatch.setattr(
        "mesh.services.apply_service.get_adapter_for_device",
        lambda device: MockAdapter(None),
    )
    monkeypatch.setattr(
        "mesh.services.sync_service.get_adapter_for_device",
        lambda device: MockAdapter(None),
    )


def test_create_device_and_profile(device_service, profile_service):
    device = device_service.create_device(
        DeviceCreate(
            name="Router1",
            ip="192.168.1.1",
            vendor=Vendor.mikrotik,
            username="admin",
            password="secret123",
        )
    )
    assert device.id is not None
    assert device.name == "Router1"

    profile = profile_service.create_profile(
        ProfileCreate(
            name="Home",
            ssid="MyWiFi",
            password="password123",
        )
    )
    assert profile.ssid == "MyWiFi"


@pytest.mark.asyncio
async def test_apply_service(db, device_service, profile_service, mock_adapter):
    device_service.create_device(
        DeviceCreate(
            name="R1",
            ip="10.0.0.1",
            vendor=Vendor.mikrotik,
            username="admin",
            password="secret123",
        )
    )
    profile = profile_service.create_profile(
        ProfileCreate(name="P1", ssid="UnifiedSSID", password="password123")
    )
    results = await ApplyService(db).apply_profile(profile.id)
    assert len(results) == 1
    assert results[0].success is True


@pytest.mark.asyncio
async def test_sync_drift_detection(db, device_service, profile_service, mock_adapter, monkeypatch):
    device_resp = device_service.create_device(
        DeviceCreate(
            name="R1",
            ip="10.0.0.1",
            vendor=Vendor.mikrotik,
            username="admin",
            password="secret123",
        )
    )
    profile = profile_service.create_profile(
        ProfileCreate(name="P1", ssid="ExpectedSSID", password="password123")
    )
    await ApplyService(db).apply_profile(profile.id)

    class DriftAdapter(MockAdapter):
        async def get_wireless_status(self) -> WirelessStatus:
            return WirelessStatus(online=True, current_ssid="WrongSSID")

    monkeypatch.setattr(
        "mesh.services.sync_service.get_adapter_for_device",
        lambda device: DriftAdapter(None),
    )

    device = db.query(Device).filter(Device.id == device_resp.id).first()
    await SyncService(db).sync_device(device)

    state = db.query(DeviceState).filter(DeviceState.device_id == device.id).first()
    assert state.drift_detected is True


def test_vault_roundtrip(test_key):
    vault = CredentialVault(test_key)
    assert vault.decrypt(vault.encrypt("hello")) == "hello"
