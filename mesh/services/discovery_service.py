import asyncio
import ipaddress
import socket
from collections.abc import AsyncIterator
from typing import Iterable

import httpx

from mesh.config import get_settings
from mesh.db.models import Firmware, Vendor
from mesh.schemas.dtos import DiscoveredDevice
from mesh.services.fingerprint import (
    DeviceFingerprint,
    fingerprint_from_hostname,
    fingerprint_from_http,
    merge_fingerprints,
)
from mesh.utils.network import (
    discovery_environment,
    filter_scannable_networks,
    is_running_in_docker,
)

PROBE_PORTS = (80, 443, 8080, 8728, 23)
HTTP_PORTS = {80, 443, 8080}


def get_local_ipv4_networks() -> list[ipaddress.IPv4Network]:
    networks: set[ipaddress.IPv4Network] = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            local_ip = sock.getsockname()[0]
            networks.add(ipaddress.ip_network(f"{local_ip}/24", strict=False))
    except OSError:
        pass

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            addr = info[4][0]
            if not addr.startswith("127."):
                networks.add(ipaddress.ip_network(f"{addr}/24", strict=False))
    except OSError:
        pass

    return filter_scannable_networks(sorted(networks, key=lambda n: str(n)))


def parse_subnets(config_value: str) -> list[ipaddress.IPv4Network]:
    networks: list[ipaddress.IPv4Network] = []
    for part in config_value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            networks.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            continue
    return networks


def parse_range_end(start: str, end: str) -> ipaddress.IPv4Address:
    end = end.strip()
    if end.isdigit():
        last_octet = int(end)
        if 0 <= last_octet <= 255:
            parts = start.strip().split(".")
            if len(parts) == 4 and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
                return ipaddress.IPv4Address(f"{parts[0]}.{parts[1]}.{parts[2]}.{last_octet}")
    return ipaddress.IPv4Address(end)


def parse_ip_range(start: str, end: str, max_hosts: int = 512) -> list[str]:
    start_ip = ipaddress.IPv4Address(start.strip())
    end_ip = parse_range_end(start, end)
    if end_ip < start_ip:
        start_ip, end_ip = end_ip, start_ip

    hosts: list[str] = []
    current = int(start_ip)
    end_int = int(end_ip)
    while current <= end_int and len(hosts) < max_hosts:
        hosts.append(str(ipaddress.IPv4Address(current)))
        current += 1
    return hosts


def default_ip_range() -> tuple[str, str]:
    """Best-effort default scan range for the local /24."""
    networks = get_local_ipv4_networks()
    if networks:
        hosts = list(networks[0].hosts())
        if hosts:
            return str(hosts[0]), str(hosts[-1])
    return "192.168.1.1", "192.168.1.254"


def parse_scan_target(
    scan_mode: str,
    subnet: str = "",
    custom_subnet: str = "",
    ip_start: str = "",
    ip_end: str = "",
) -> tuple[list[ipaddress.IPv4Network], list[str], list[str]]:
    """Return networks to scan, explicit host IPs, and human-readable labels."""
    mode = (scan_mode or "range").strip().lower()
    networks: list[ipaddress.IPv4Network] = []
    hosts: list[str] = []
    labels: list[str] = []

    if mode == "range":
        if not ip_start.strip() or not ip_end.strip():
            raise ValueError("Укажите начальный и конечный IP диапазона")
        hosts = parse_ip_range(ip_start, ip_end)
        if not hosts:
            raise ValueError("Диапазон IP пуст")
        labels.append(f"{ip_start.strip()} — {ip_end.strip()}")
        return networks, hosts, labels

    if mode == "subnet":
        target = (custom_subnet or subnet).strip()
        if not target:
            raise ValueError("Выберите подсеть или введите CIDR вручную")
        try:
            networks = [ipaddress.ip_network(target, strict=False)]
        except ValueError as exc:
            raise ValueError(f"Некорректная подсеть: {target}") from exc
        labels.append(str(networks[0]))
        return networks, hosts, labels

    return networks, hosts, labels


def iter_hosts(network: ipaddress.IPv4Network) -> Iterable[str]:
    if network.num_addresses <= 2:
        return
    hosts = list(network.hosts())
    if len(hosts) > 512:
        hosts = hosts[:512]
    for host in hosts:
        yield str(host)


async def _tcp_open(ip: str, port: int, timeout: float) -> bool:
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout=timeout)
        writer.close()
        await writer.wait_closed()
        return True
    except (OSError, asyncio.TimeoutError):
        return False


async def _fingerprint_mikrotik_api(ip: str, timeout: float) -> DeviceFingerprint | None:
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(ip, 8728), timeout=timeout)
        writer.close()
        await writer.wait_closed()
        return DeviceFingerprint(
            vendor=Vendor.mikrotik,
            firmware=Firmware.routeros,
            confidence="high",
            device_type="router",
            model_hint="mikrotik",
            product_name="MikroTik RouterOS",
        )
    except (OSError, asyncio.TimeoutError):
        return None


async def scan_host(
    ip: str,
    timeout: float,
    ports: tuple[int, ...] = PROBE_PORTS,
    http_client: httpx.AsyncClient | None = None,
) -> DiscoveredDevice | None:
    open_ports: list[int] = []
    port_results = await asyncio.gather(*[_tcp_open(ip, port, timeout) for port in ports])
    for port, is_open in zip(ports, port_results):
        if is_open:
            open_ports.append(port)

    if not open_ports:
        return None

    hostname: str | None = None
    try:
        hostname = socket.gethostbyaddr(ip)[0]
    except (socket.herror, socket.gaierror, OSError):
        hostname = None

    fps: list[DeviceFingerprint | None] = [fingerprint_from_hostname(hostname)]

    if 8728 in open_ports:
        fps.append(await _fingerprint_mikrotik_api(ip, timeout))

    http_port = next((p for p in open_ports if p in HTTP_PORTS), None)
    if http_port:
        fps.append(await fingerprint_from_http(ip, http_port, timeout, client=http_client))

    merged = merge_fingerprints(*fps)

    return DiscoveredDevice(
        ip=ip,
        hostname=hostname,
        vendor=merged.vendor,
        firmware=merged.firmware,
        vendor_confidence=merged.confidence,
        device_type=merged.device_type,
        model=merged.model,
        product_name=merged.product_name,
        open_ports=open_ports,
        model_hint=merged.model_hint,
    )


class DiscoveryService:
    def __init__(self, exclude_ips: set[str] | None = None) -> None:
        self.settings = get_settings()
        self.exclude_ips = exclude_ips or set()
        self.timeout = self.settings.mesh_discovery_timeout_seconds
        self.ports = tuple(
            int(p.strip())
            for p in self.settings.mesh_discovery_ports.split(",")
            if p.strip().isdigit()
        ) or PROBE_PORTS

    def get_subnets(self) -> list[ipaddress.IPv4Network]:
        configured = parse_subnets(self.settings.mesh_discovery_subnets)
        if configured:
            return configured
        if is_running_in_docker():
            return []
        return get_local_ipv4_networks()

    def get_available_subnets(self) -> list[ipaddress.IPv4Network]:
        configured = parse_subnets(self.settings.mesh_discovery_subnets)
        if configured:
            return sorted(configured, key=lambda n: str(n))

        local = get_local_ipv4_networks()
        if is_running_in_docker():
            return local
        return sorted(local, key=lambda n: str(n))

    def get_discovery_context(self) -> dict[str, str | bool]:
        return {"in_docker": False, "warning": ""}

    async def scan_hosts(self, hosts: list[str]) -> list[DiscoveredDevice]:
        if not hosts:
            return []

        semaphore = asyncio.Semaphore(self.settings.mesh_discovery_concurrency)

        async def _scan_one(ip: str, http_client: httpx.AsyncClient | None = None) -> DiscoveredDevice | None:
            if ip in self.exclude_ips:
                return None
            async with semaphore:
                return await scan_host(ip, self.timeout, self.ports, http_client=http_client)

        limits = httpx.Limits(max_connections=50, max_keepalive_connections=20)
        async with httpx.AsyncClient(timeout=self.timeout, verify=False, limits=limits) as http_client:
            results = await asyncio.gather(*[_scan_one(ip, http_client) for ip in hosts])
        found = [r for r in results if r is not None]
        found.sort(key=lambda d: (d.vendor is None, d.ip))
        return found

    async def scan_subnet(self, network: ipaddress.IPv4Network) -> list[DiscoveredDevice]:
        hosts = [ip for ip in iter_hosts(network) if ip not in self.exclude_ips]
        return await self.scan_hosts(hosts)

    async def scan(
        self,
        scan_mode: str = "all",
        subnet: str = "",
        custom_subnet: str = "",
        ip_start: str = "",
        ip_end: str = "",
    ) -> tuple[list[DiscoveredDevice], list[str], int]:
        networks, explicit_hosts, labels = parse_scan_target(
            scan_mode, subnet, custom_subnet, ip_start, ip_end
        )
        if not labels and scan_mode == "all":
            networks = self.get_subnets()
            if not networks:
                if is_running_in_docker():
                    raise ValueError(
                        "В Docker авто-поиск недоступен. Задайте MESH_DISCOVERY_SUBNETS в .env "
                        "или выберите «Одна подсеть» / «Диапазон IP»."
                    )
                raise ValueError("Подсети для сканирования не определены")
            labels = [str(n) for n in networks]

        all_results: list[DiscoveredDevice] = []
        seen_ips: set[str] = set()
        scanned_hosts = 0

        if explicit_hosts:
            scanned_hosts = len([ip for ip in explicit_hosts if ip not in self.exclude_ips])
            batch = await self.scan_hosts(explicit_hosts)
            for device in batch:
                if device.ip not in seen_ips:
                    seen_ips.add(device.ip)
                    all_results.append(device)
        else:
            for network in networks:
                hosts = [ip for ip in iter_hosts(network) if ip not in self.exclude_ips]
                scanned_hosts += len(hosts)
                batch = await self.scan_subnet(network)
                for device in batch:
                    if device.ip not in seen_ips:
                        seen_ips.add(device.ip)
                        all_results.append(device)

        return all_results, labels, scanned_hosts

    async def scan_all(self) -> list[DiscoveredDevice]:
        devices, _, _ = await self.scan(scan_mode="all")
        return devices

    def _collect_hosts(
        self,
        scan_mode: str = "all",
        subnet: str = "",
        custom_subnet: str = "",
        ip_start: str = "",
        ip_end: str = "",
    ) -> tuple[list[str], list[str]]:
        networks, explicit_hosts, labels = parse_scan_target(
            scan_mode, subnet, custom_subnet, ip_start, ip_end
        )
        if not labels and scan_mode == "all":
            networks = self.get_subnets()
            if not networks:
                if is_running_in_docker():
                    raise ValueError(
                        "В Docker авто-поиск недоступен. Задайте MESH_DISCOVERY_SUBNETS в .env "
                        "или выберите «Одна подсеть» / «Диапазон IP»."
                    )
                raise ValueError("Подсети для сканирования не определены")
            labels = [str(n) for n in networks]

        hosts: list[str] = []
        if explicit_hosts:
            hosts = [ip for ip in explicit_hosts if ip not in self.exclude_ips]
        else:
            for network in networks:
                hosts.extend(ip for ip in iter_hosts(network) if ip not in self.exclude_ips)
        return hosts, labels

    async def scan_streaming(
        self,
        scan_mode: str = "all",
        subnet: str = "",
        custom_subnet: str = "",
        ip_start: str = "",
        ip_end: str = "",
    ) -> AsyncIterator[dict]:
        hosts, labels = self._collect_hosts(scan_mode, subnet, custom_subnet, ip_start, ip_end)
        total = len(hosts)
        found = 0
        scanned = 0
        yield {"type": "start", "total": total, "labels": labels}

        semaphore = asyncio.Semaphore(self.settings.mesh_discovery_concurrency)
        limits = httpx.Limits(max_connections=50, max_keepalive_connections=20)

        async with httpx.AsyncClient(timeout=self.timeout, verify=False, limits=limits) as http_client:
            async def _scan_one(ip: str) -> DiscoveredDevice | None:
                async with semaphore:
                    return await scan_host(ip, self.timeout, self.ports, http_client=http_client)

            tasks = {asyncio.create_task(_scan_one(ip)): ip for ip in hosts}
            for task in asyncio.as_completed(tasks.keys()):
                scanned += 1
                device = await task
                progress = int((scanned / total) * 100) if total else 100
                event = {
                    "type": "progress",
                    "scanned": scanned,
                    "total": total,
                    "found": found,
                    "progress": progress,
                }
                if device:
                    found += 1
                    event["found"] = found
                    event["device"] = device.model_dump(mode="json")
                yield event
