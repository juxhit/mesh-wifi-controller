import hashlib
from typing import Any

import httpx

from mesh.adapters.base import DeviceAdapter
from mesh.schemas.dtos import (
    ApplyResult,
    BandConfigDTO,
    ClientInfo,
    GuestConfigDTO,
    WifiProfileDTO,
    WirelessConfigDTO,
    WirelessStatus,
)

KEENETIC_PORTS = (80, 8080, 443)
RCI_ROOT = "/rci"


from mesh.utils.rssi import normalize_mac, parse_rssi


def _host_is_online(host: dict) -> bool:
    if "active" in host:
        val = host["active"]
        if isinstance(val, bool):
            return val
        return str(val).lower() in ("yes", "true", "1", "up", "on")
    if "reachable" in host:
        val = host["reachable"]
        if isinstance(val, bool):
            return val
        return str(val).lower() in ("yes", "true", "1")
    if "idle" in host:
        val = host["idle"]
        if isinstance(val, bool):
            return not val
        return str(val).lower() not in ("yes", "true", "1")
    return True


def _iface_label(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("id") or value.get("name") or "")
    return str(value or "")


def _format_keenetic_ap(ap: Any) -> str:
    ap = _iface_label(ap)
    lower = ap.lower()
    if "bridge" in lower:
        return "LAN"
    is_guest = "guest" in lower or "/accesspoint1" in lower
    if "wifimaster0" in lower:
        return "2.4 GHz Guest" if is_guest else "2.4 GHz"
    if "wifimaster1" in lower:
        return "5 GHz Guest" if is_guest else "5 GHz"
    return ap or "—"


class KeeneticAdapter(DeviceAdapter):
    capabilities = {"monitor", "apply", "clients", "inspector", "guest"}
    """Keenetic NDMS adapter via RCI HTTP API with challenge-response auth."""

    def __init__(self, credentials) -> None:
        super().__init__(credentials)
        self._client: httpx.AsyncClient | None = None
        self._base_url: str | None = None
        self._authenticated = False

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=15.0, follow_redirects=True, verify=False)
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
        self._authenticated = False
        self._base_url = None

    async def _resolve_base_url(self) -> str | None:
        if self._base_url:
            return self._base_url
        client = await self._get_client()
        scheme = "http"
        for port in KEENETIC_PORTS:
            base = f"{scheme}://{self.credentials.ip}:{port}"
            try:
                resp = await client.get(f"{base}/auth")
                if resp.status_code in (200, 401) and (
                    resp.headers.get("X-NDM-Challenge") or resp.headers.get("X-NDM-Realm")
                ):
                    self._base_url = base
                    return base
                resp_rci = await client.get(f"{base}{RCI_ROOT}/")
                if resp_rci.status_code in (200, 401):
                    self._base_url = base
                    return base
            except httpx.HTTPError:
                continue
        self._base_url = f"http://{self.credentials.ip}"
        return self._base_url

    async def _authenticate(self) -> bool:
        if self._authenticated:
            return True
        base = await self._resolve_base_url()
        client = await self._get_client()

        try:
            resp = await client.get(f"{base}/auth")
            if resp.status_code == 401:
                challenge = resp.headers.get("X-NDM-Challenge", "")
                realm = resp.headers.get("X-NDM-Realm", "")
                if challenge and realm:
                    md5_hash = hashlib.md5(
                        f"{self.credentials.username}:{realm}:{self.credentials.password}".encode()
                    ).hexdigest()
                    sha_hash = hashlib.sha256(f"{challenge}{md5_hash}".encode()).hexdigest()
                    auth_resp = await client.post(
                        f"{base}/auth",
                        json={"login": self.credentials.username, "password": sha_hash},
                    )
                    if auth_resp.status_code == 200:
                        self._authenticated = True
                        return True

            import base64

            auth_string = base64.b64encode(
                f"{self.credentials.username}:{self.credentials.password}".encode()
            ).decode()
            rci_resp = await client.get(
                f"{base}{RCI_ROOT}/",
                headers={"Authorization": f"Basic {auth_string}"},
            )
            if rci_resp.status_code == 200:
                self._authenticated = True
                return True
        except httpx.HTTPError:
            return False
        return False

    async def _rci_get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        if not await self._authenticate():
            return None
        base = await self._resolve_base_url()
        client = await self._get_client()
        url = f"{base}{RCI_ROOT}/{path.lstrip('/')}"
        resp = await client.get(url, params=params)
        if resp.status_code == 200:
            return resp.json()
        return None

    async def _rci_post(self, path: str, body: Any) -> bool:
        if not await self._authenticate():
            return False
        base = await self._resolve_base_url()
        client = await self._get_client()
        url = f"{base}{RCI_ROOT}/{path.lstrip('/')}"
        resp = await client.post(url, json=body)
        return resp.status_code in (200, 204)

    def _parse_interfaces(self, data: Any) -> list[dict[str, Any]]:
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if not isinstance(data, dict):
            return []
        items: list[dict[str, Any]] = []
        for key, value in data.items():
            if isinstance(value, dict):
                item = dict(value)
                item.setdefault("id", key)
                item.setdefault("name", key)
                items.append(item)
        return items

    def _find_access_points(self, interfaces: list[dict[str, Any]]) -> list[dict[str, Any]]:
        aps: list[dict[str, Any]] = []
        for item in interfaces:
            name = str(item.get("id") or item.get("name") or "")
            traits = [str(t).lower() for t in item.get("traits", []) if t]
            itype = str(item.get("type", "")).lower()
            if "accesspoint" in name.lower() or "accesspoint" in itype or "ap" in traits:
                aps.append(item)
            elif "wifimaster" in name.lower() and "accesspoint" in name.lower():
                aps.append(item)
        return aps

    async def test_connection(self) -> bool:
        try:
            ok = await self._authenticate()
            if ok:
                info = await self._rci_get("show/system")
                return info is not None
            return False
        except httpx.HTTPError:
            return False
        finally:
            await self.close()

    async def get_wireless_status(self) -> WirelessStatus:
        try:
            if not await self._authenticate():
                return WirelessStatus(online=False)

            interfaces_raw = await self._rci_get("show/interface")
            interfaces = self._parse_interfaces(interfaces_raw)
            aps = self._find_access_points(interfaces)

            ssids: list[str] = []
            for ap in aps:
                ssid = ap.get("ssid") or ap.get("SSID")
                if ssid:
                    ssids.append(str(ssid))

            clients = await self._rci_get("show/ip/hotspot/host")
            clients_count = 0
            if isinstance(clients, list):
                clients_count = len(clients)
            elif isinstance(clients, dict):
                hosts = clients.get("hosts") or clients.get("host") or []
                clients_count = len(hosts) if isinstance(hosts, list) else 0

            system = await self._rci_get("show/system") or {}
            version = await self._rci_get("show/version") or {}

            return WirelessStatus(
                online=True,
                current_ssid=ssids[0] if ssids else None,
                clients_count=clients_count,
                model=system.get("model") or system.get("platform"),
                firmware=version.get("version") or version.get("release"),
            )
        except httpx.HTTPError:
            return WirelessStatus(online=False)
        finally:
            await self.close()

    async def get_wireless_config(self) -> WirelessConfigDTO:
        try:
            if not await self._authenticate():
                return WirelessConfigDTO(online=False)

            interfaces_raw = await self._rci_get("show/interface")
            interfaces = self._parse_interfaces(interfaces_raw)
            aps = self._find_access_points(interfaces)

            bands: list[BandConfigDTO] = []
            guest: GuestConfigDTO | None = None

            for ap in aps:
                name = str(ap.get("id") or ap.get("name") or "")
                ssid = ap.get("ssid") or ap.get("SSID")
                security_obj = ap.get("security") or {}
                security = security_obj.get("authentication") if isinstance(security_obj, dict) else None
                name_lower = name.lower()
                is_guest = "guest" in name_lower
                band = "2.4ghz" if "wifimaster0" in name_lower else "5ghz" if "wifimaster1" in name_lower else "unknown"
                enabled = str(ap.get("state", "")).lower() == "up" or ap.get("enabled", True) is not False

                if is_guest:
                    guest = GuestConfigDTO(ssid=str(ssid) if ssid else None, security=security, enabled=enabled)
                else:
                    bands.append(
                        BandConfigDTO(
                            name=name,
                            band=band,
                            ssid=str(ssid) if ssid else None,
                            security=security,
                            channel=str(ap.get("channel")) if ap.get("channel") else None,
                            enabled=enabled,
                        )
                    )

            clients = await self._rci_get("show/ip/hotspot/host")
            clients_count = len(clients) if isinstance(clients, list) else 0
            system = await self._rci_get("show/system") or {}
            version = await self._rci_get("show/version") or {}

            return WirelessConfigDTO(
                online=True,
                identity=system.get("hostname"),
                model=system.get("model") or system.get("platform"),
                firmware=version.get("version") or version.get("release"),
                uptime=system.get("uptime"),
                bands=bands,
                guest=guest,
                clients_count=clients_count,
            )
        except httpx.HTTPError:
            return WirelessConfigDTO(online=False)
        finally:
            await self.close()

    async def apply_profile(self, profile: WifiProfileDTO) -> ApplyResult:
        try:
            if not await self._authenticate():
                return ApplyResult(success=False, message="Failed to authenticate with Keenetic router")

            interfaces_raw = await self._rci_get("show/interface")
            interfaces = self._parse_interfaces(interfaces_raw)
            aps = self._find_access_points(interfaces)

            if not aps:
                return ApplyResult(success=False, message="No Wi-Fi AccessPoint interfaces found on Keenetic")

            applied = 0
            auth_type = "wpa2-psk" if profile.security.value == "wpa2" else "wpa3-psk"

            for ap in aps:
                name = str(ap.get("id") or ap.get("name") or "")
                if not name:
                    continue

                name_lower = name.lower()
                is_guest = "guest" in name_lower

                if is_guest:
                    if not profile.guest_enabled or not profile.guest_ssid or not profile.guest_password:
                        continue
                    target_ssid = profile.guest_ssid
                    target_password = profile.guest_password
                else:
                    is_2g = "wifimaster0" in name_lower or "/accesspoint0" in name_lower
                    is_5g = "wifimaster1" in name_lower or "/accesspoint1" in name_lower

                    if is_2g and not profile.band_2g:
                        continue
                    if is_5g and not profile.band_5g:
                        continue
                    if not is_2g and not is_5g:
                        if not profile.band_2g and not profile.band_5g:
                            continue
                    target_ssid = profile.ssid
                    target_password = profile.password

                payload = {
                    "interface": {
                        name: {
                            "ssid": target_ssid,
                            "security": {
                                "authentication": auth_type,
                                "wpa-psk": target_password,
                            },
                        }
                    }
                }
                ok = await self._rci_post("interface", payload)
                if not ok:
                    payload_alt = {
                        name: {
                            "ssid": target_ssid,
                            "security": {
                                "authentication": auth_type,
                                "wpa-psk": target_password,
                            },
                        }
                    }
                    ok = await self._rci_post("interface", payload_alt)
                if ok:
                    applied += 1

            if applied == 0:
                return ApplyResult(
                    success=False,
                    message="Failed to apply Wi-Fi profile on Keenetic AccessPoint interfaces",
                )

            return ApplyResult(success=True, message=f"Applied profile to {applied} AccessPoint(s)")
        except httpx.HTTPError as exc:
            return ApplyResult(success=False, message=f"HTTP error: {exc}")
        finally:
            await self.close()

    async def _association_by_mac(self) -> dict[str, dict[str, Any]]:
        data = await self._rci_get("show/associations")
        assoc_map: dict[str, dict[str, Any]] = {}
        stations: list[Any] = []
        if isinstance(data, list):
            stations = data
        elif isinstance(data, dict):
            raw = data.get("station") or data.get("stations") or []
            if isinstance(raw, dict):
                stations = list(raw.values())
            elif isinstance(raw, list):
                stations = raw
        for station in stations:
            if not isinstance(station, dict):
                continue
            mac = normalize_mac(str(station.get("mac") or ""))
            if not mac:
                continue
            ap_raw = _iface_label(station.get("ap"))
            assoc_map[mac] = {
                "rssi": parse_rssi(station.get("rssi")),
                "connected_ap": _format_keenetic_ap(ap_raw) if ap_raw else None,
            }
        return assoc_map

    async def list_clients(self) -> list[ClientInfo]:
        try:
            if not await self._authenticate():
                return []
            assoc_by_mac = await self._association_by_mac()
            data = await self._rci_get("show/ip/hotspot/host")
            clients: list[ClientInfo] = []
            hosts: list[Any] = []
            if isinstance(data, list):
                hosts = data
            elif isinstance(data, dict):
                raw = data.get("hosts") or data.get("host") or []
                hosts = raw if isinstance(raw, list) else list(raw.values()) if isinstance(raw, dict) else []

            for host in hosts:
                if not isinstance(host, dict):
                    continue
                mac = str(host.get("mac") or host.get("mac-address") or "")
                mac_key = normalize_mac(mac)
                assoc = assoc_by_mac.get(mac_key, {})
                rssi = parse_rssi(host.get("rssi") or host.get("signal")) or assoc.get("rssi")
                connected_ap = assoc.get("connected_ap")
                if not connected_ap and host.get("interface"):
                    connected_ap = _format_keenetic_ap(_iface_label(host.get("interface")))
                clients.append(
                    ClientInfo(
                        mac=mac,
                        hostname=host.get("name") or host.get("hostname"),
                        ip=host.get("ip") or host.get("address"),
                        online=_host_is_online(host),
                        rssi=rssi,
                        connected_ap=connected_ap,
                    )
                )
            return clients
        except httpx.HTTPError:
            return []
        finally:
            await self.close()


async def probe_keenetic(ip: str, timeout: float = 1.5) -> bool:
    """Return True if host looks like a Keenetic router (for network discovery)."""
    async with httpx.AsyncClient(timeout=timeout, verify=False) as client:
        for port in (80, 8080):
            try:
                resp = await client.get(f"http://{ip}:{port}/auth")
                if resp.headers.get("X-NDM-Challenge") or resp.headers.get("X-NDM-Realm"):
                    return True
            except httpx.HTTPError:
                continue
    return False
