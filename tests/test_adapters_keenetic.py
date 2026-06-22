import pytest

from mesh.adapters.keenetic import KeeneticAdapter
from mesh.db.models import SecurityType, Vendor
from mesh.schemas.dtos import DeviceCredentials, WifiProfileDTO
from mesh.services.discovery_service import (
    get_local_ipv4_networks,
    parse_subnets,
    scan_host,
)


@pytest.fixture
def credentials():
    return DeviceCredentials(
        ip="192.168.1.1",
        username="admin",
        password="test",
        vendor=Vendor.keenetic,
        model_hint="keenetic",
    )


@pytest.fixture
def adapter(credentials):
    return KeeneticAdapter(credentials)


def test_keenetic_adapter_instantiation(adapter):
    assert adapter.credentials.vendor == Vendor.keenetic


@pytest.mark.asyncio
async def test_keenetic_test_connection_fails_without_device(adapter):
    result = await adapter.test_connection()
    assert result is False


@pytest.mark.asyncio
async def test_keenetic_wireless_status_offline(adapter):
    status = await adapter.get_wireless_status()
    assert status.online is False


def test_parse_subnets():
    nets = parse_subnets("192.168.1.0/24, 10.0.0.0/24")
    assert len(nets) == 2
    assert str(nets[0]) == "192.168.1.0/24"


def test_parse_ip_range_shorthand_end():
    from mesh.services.discovery_service import parse_ip_range

    hosts = parse_ip_range("192.168.1.1", "10")
    assert hosts[0] == "192.168.1.1"
    assert hosts[-1] == "192.168.1.10"
    assert len(hosts) == 10


def test_parse_scan_target_subnet():
    from mesh.services.discovery_service import parse_scan_target

    networks, hosts, labels = parse_scan_target("subnet", subnet="192.168.1.0/24")
    assert str(networks[0]) == "192.168.1.0/24"
    assert hosts == []
    assert labels == ["192.168.1.0/24"]


def test_parse_scan_target_range():
    from mesh.services.discovery_service import parse_scan_target

    networks, hosts, labels = parse_scan_target("range", ip_start="10.0.0.1", ip_end="10.0.0.3")
    assert networks == []
    assert hosts == ["10.0.0.1", "10.0.0.2", "10.0.0.3"]
    assert "10.0.0.1" in labels[0]


def test_get_local_ipv4_networks():
    networks = get_local_ipv4_networks()
    assert isinstance(networks, list)


@pytest.mark.asyncio
async def test_scan_host_no_open_ports():
    result = await scan_host("127.0.0.1", timeout=0.2, ports=(59999,))
    assert result is None
