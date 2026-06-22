from unittest.mock import patch

import ipaddress

from mesh.services.discovery_service import DiscoveryService, get_local_ipv4_networks, parse_subnets
from mesh.utils.network import filter_scannable_networks, is_container_attached_network


def test_filter_scannable_networks_removes_docker_bridge():
    docker_net = ipaddress.ip_network("172.18.0.0/24")
    lan_net = ipaddress.ip_network("192.168.1.0/24")
    with patch("mesh.utils.network.is_running_in_docker", return_value=True):
        with patch(
            "mesh.utils.network.get_container_ipv4_addresses",
            return_value=[ipaddress.ip_address("172.18.0.2")],
        ):
            filtered = filter_scannable_networks([docker_net, lan_net])
    assert lan_net in filtered
    assert docker_net not in filtered


def test_is_container_attached_network():
    net = ipaddress.ip_network("172.18.0.0/24")
    with patch("mesh.utils.network.is_running_in_docker", return_value=True):
        with patch(
            "mesh.utils.network.get_container_ipv4_addresses",
            return_value=[ipaddress.ip_address("172.18.0.2")],
        ):
            assert is_container_attached_network(net) is True
            assert is_container_attached_network(ipaddress.ip_network("192.168.1.0/24")) is False


def test_discovery_service_subnets_in_docker_without_config(monkeypatch):
    monkeypatch.setenv("MESH_DISCOVERY_SUBNETS", "")
    from mesh.config import get_settings

    get_settings.cache_clear()
    with patch("mesh.services.discovery_service.is_running_in_docker", return_value=True):
        service = DiscoveryService()
        assert service.get_subnets() == []


def test_discovery_service_subnets_in_docker_with_config(monkeypatch):
    monkeypatch.setenv("MESH_DISCOVERY_SUBNETS", "192.168.1.0/24,10.0.0.0/24")
    from mesh.config import get_settings

    get_settings.cache_clear()
    with patch("mesh.services.discovery_service.is_running_in_docker", return_value=True):
        service = DiscoveryService()
        subnets = service.get_subnets()
        assert len(subnets) == 2
        assert str(subnets[0]) == "192.168.1.0/24"
