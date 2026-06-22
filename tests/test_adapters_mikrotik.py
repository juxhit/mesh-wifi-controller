import pytest

from mesh.adapters.mikrotik import MikrotikAdapter
from mesh.schemas.dtos import DeviceCredentials, WifiProfileDTO
from mesh.db.models import SecurityType, Vendor


@pytest.fixture
def credentials():
    return DeviceCredentials(
        ip="192.168.88.1",
        username="admin",
        password="test",
        vendor=Vendor.mikrotik,
    )


@pytest.fixture
def adapter(credentials):
    return MikrotikAdapter(credentials)


@pytest.fixture
def profile_dto():
    return WifiProfileDTO(
        ssid="TestNetwork",
        password="testpassword123",
        band_2g=True,
        band_5g=True,
        security=SecurityType.wpa2,
    )


def test_mikrotik_adapter_instantiation(adapter):
    assert adapter.credentials.ip == "192.168.88.1"
    assert adapter.API_PORT == 8728


@pytest.mark.asyncio
async def test_mikrotik_test_connection_fails_without_device(adapter):
    result = await adapter.test_connection()
    assert result is False


@pytest.mark.asyncio
async def test_mikrotik_wireless_status_offline(adapter):
    status = await adapter.get_wireless_status()
    assert status.online is False
