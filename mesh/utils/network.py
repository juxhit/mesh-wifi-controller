"""Network environment helpers (Docker-aware discovery)."""

from __future__ import annotations

import ipaddress
import socket
from pathlib import Path


def is_running_in_docker() -> bool:
    if Path("/.dockerenv").exists():
        return True
    try:
        cgroup = Path("/proc/1/cgroup").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return "docker" in cgroup or "containerd" in cgroup or "kube" in cgroup


def get_container_ipv4_addresses() -> list[ipaddress.IPv4Address]:
    addresses: list[ipaddress.IPv4Address] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            addr = ipaddress.ip_address(info[4][0])
            if not addr.is_loopback:
                addresses.append(addr)
    except OSError:
        pass

    if not addresses:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.connect(("8.8.8.8", 80))
                addresses.append(ipaddress.ip_address(sock.getsockname()[0]))
        except OSError:
            pass
    return addresses


def is_container_attached_network(network: ipaddress.IPv4Network) -> bool:
    """True when the network is the container's own bridge/compose network."""
    if not is_running_in_docker():
        return False
    container_ips = get_container_ipv4_addresses()
    if not container_ips:
        return network.overlaps(ipaddress.ip_network("172.16.0.0/12"))
    return any(ip in network for ip in container_ips)


def filter_scannable_networks(
    networks: list[ipaddress.IPv4Network],
    *,
    in_docker: bool | None = None,
) -> list[ipaddress.IPv4Network]:
    docker = is_running_in_docker() if in_docker is None else in_docker
    if not docker:
        return networks
    return [net for net in networks if not is_container_attached_network(net)]


def discovery_environment() -> dict[str, str | bool]:
    in_docker = is_running_in_docker()
    if not in_docker:
        return {"in_docker": False, "warning": ""}

    return {
        "in_docker": True,
        "warning": (
            "Контейнер Docker не видит LAN автоматически. "
            "Укажите подсети в MESH_DISCOVERY_SUBNETS или выберите подсеть/диапазон вручную. "
            "На Linux для полного доступа к сети: docker compose -f docker-compose.yml "
            "-f docker-compose.host.yml up -d"
        ),
    }
