import asyncio
from functools import partial

import librouteros
from librouteros.exceptions import TrapError
from mesh.utils.rssi import parse_rssi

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


class MikrotikAdapter(DeviceAdapter):
    capabilities = {"monitor", "apply", "clients", "inspector", "guest"}
    """RouterOS API adapter for MikroTik devices."""

    API_PORT = 8728

    def _connect(self):
        return librouteros.connect(
            host=self.credentials.ip,
            username=self.credentials.username,
            password=self.credentials.password,
            port=self.API_PORT,
        )

    async def _run(self, func, *args, **kwargs):
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, partial(func, *args, **kwargs))

    async def test_connection(self) -> bool:
        try:
            api = await self._run(self._connect)
            try:
                identity = list(api.path("system", "identity").select("name"))
                return bool(identity)
            finally:
                api.close()
        except (TrapError, OSError, ConnectionError):
            return False

    async def get_wireless_status(self) -> WirelessStatus:
        try:
            api = await self._run(self._connect)
            try:
                ssids: list[str] = []
                clients_count = 0

                for wlan in api.path("interface", "wireless").select("ssid", "disabled"):
                    if wlan.get("disabled") == "false" and wlan.get("ssid"):
                        ssids.append(wlan["ssid"])

                for wlanif in api.path("interface", "wifi").select("configuration.ssid", "disabled"):
                    if wlanif.get("disabled") == "false":
                        cfg = wlanif.get("configuration.ssid")
                        if cfg:
                            ssids.append(cfg)

                try:
                    clients_count = len(list(api.path("interface", "wireless", "registration-table")))
                except TrapError:
                    try:
                        clients_count = len(list(api.path("interface", "wifi", "registration-table")))
                    except TrapError:
                        clients_count = 0

                identity = list(api.path("system", "identity").select("name"))
                resource = list(api.path("system", "resource").select("version", "board-name"))

                model = resource[0].get("board-name") if resource else None
                firmware = resource[0].get("version") if resource else None

                current_ssid = ssids[0] if ssids else None
                return WirelessStatus(
                    online=True,
                    current_ssid=current_ssid,
                    clients_count=clients_count,
                    model=model,
                    firmware=firmware,
                )
            finally:
                api.close()
        except (TrapError, OSError, ConnectionError) as exc:
            return WirelessStatus(online=False, current_ssid=None, clients_count=0)

    async def get_wireless_config(self) -> WirelessConfigDTO:
        try:
            api = await self._run(self._connect)
            try:
                bands: list[BandConfigDTO] = []
                guest: GuestConfigDTO | None = None
                sec_profiles = {
                    row["name"]: row
                    for row in api.path("interface", "wireless", "security-profiles").select(
                        "name", "authentication-types"
                    )
                }

                for wlan in api.path("interface", "wireless").select(
                    "name", "ssid", "disabled", "channel", "tx-power", "security-profile", "band"
                ):
                    name = wlan.get("name") or "wlan"
                    disabled = wlan.get("disabled") == "true"
                    sec_name = wlan.get("security-profile", "")
                    sec = sec_profiles.get(sec_name, {})
                    security = sec.get("authentication-types")
                    band_label = wlan.get("band") or ("5ghz" if "5" in name.lower() else "2ghz")
                    entry = BandConfigDTO(
                        name=name,
                        band=band_label,
                        ssid=wlan.get("ssid"),
                        security=security,
                        channel=wlan.get("channel"),
                        tx_power=wlan.get("tx-power"),
                        enabled=not disabled,
                    )
                    if "guest" in name.lower():
                        guest = GuestConfigDTO(ssid=wlan.get("ssid"), security=security, enabled=not disabled)
                    else:
                        bands.append(entry)

                try:
                    clients_count = len(list(api.path("interface", "wireless", "registration-table")))
                except TrapError:
                    clients_count = 0

                identity_rows = list(api.path("system", "identity").select("name"))
                resource = list(
                    api.path("system", "resource").select("version", "board-name", "uptime")
                )
                identity = identity_rows[0].get("name") if identity_rows else None
                model = resource[0].get("board-name") if resource else None
                firmware = resource[0].get("version") if resource else None
                uptime = resource[0].get("uptime") if resource else None

                return WirelessConfigDTO(
                    online=True,
                    identity=identity,
                    model=model,
                    firmware=firmware,
                    uptime=uptime,
                    bands=bands,
                    guest=guest,
                    clients_count=clients_count,
                )
            finally:
                api.close()
        except (TrapError, OSError, ConnectionError):
            return WirelessConfigDTO(online=False)

    async def apply_profile(self, profile: WifiProfileDTO) -> ApplyResult:
        try:
            api = await self._run(self._connect)
            try:
                applied = 0
                security_profile_name = "mesh-wifi-sec"

                sec_path = api.path("/interface/wireless/security-profiles")
                existing_sec = list(sec_path.select("name").where("name", security_profile_name))
                sec_params = {
                    "name": security_profile_name,
                    "mode": "dynamic-keys",
                    "authentication-types": "wpa2-psk",
                    "wpa2-pre-shared-key": profile.password,
                }
                if existing_sec:
                    sec_path.update(**{".id": existing_sec[0][".id"], **sec_params})
                else:
                    sec_path.add(**sec_params)

                wireless_path = api.path("/interface/wireless")
                for wlan in wireless_path.select(".id", "disabled"):
                    if wlan.get("disabled") == "true":
                        continue
                    wireless_path.update(
                        **{
                            ".id": wlan[".id"],
                            "ssid": profile.ssid,
                            "security-profile": security_profile_name,
                            "disabled": "false",
                        }
                    )
                    applied += 1

                wifi_path = api.path("/interface/wifi")
                for wifi_iface in wifi_path.select(".id", "disabled"):
                    if wifi_iface.get("disabled") == "true":
                        continue
                    config_path = api.path("/interface/wifi/configuration")
                    cfg_name = f"mesh-wifi-{wifi_iface['.id']}"
                    existing_cfg = list(config_path.select(".id").where("name", cfg_name))
                    cfg_params = {
                        "name": cfg_name,
                        "ssid": profile.ssid,
                        "security": security_profile_name,
                    }
                    if existing_cfg:
                        config_path.update(**{".id": existing_cfg[0][".id"], **cfg_params})
                    else:
                        config_path.add(**cfg_params)

                    sec_wifi_path = api.path("/interface/wifi/security")
                    existing_wifi_sec = list(sec_wifi_path.select(".id").where("name", security_profile_name))
                    wifi_sec_params = {
                        "name": security_profile_name,
                        "authentication-types": "wpa2-psk",
                        "passphrase": profile.password,
                    }
                    if existing_wifi_sec:
                        sec_wifi_path.update(**{".id": existing_wifi_sec[0][".id"], **wifi_sec_params})
                    else:
                        sec_wifi_path.add(**wifi_sec_params)

                    wifi_path.update(
                        **{
                            ".id": wifi_iface[".id"],
                            "configuration": cfg_name,
                            "security": security_profile_name,
                            "disabled": "false",
                        }
                    )
                    applied += 1

                if applied == 0:
                    return ApplyResult(success=False, message="No active wireless interfaces found on device")

                guest_msg = ""
                if profile.guest_enabled and profile.guest_ssid and profile.guest_password:
                    guest_applied = await self._apply_guest(api, profile)
                    if guest_applied:
                        guest_msg = f"; guest SSID applied to {guest_applied} interface(s)"
                    else:
                        guest_msg = "; guest: no guest interface found (name contains 'guest')"

                return ApplyResult(success=True, message=f"Applied profile to {applied} interface(s){guest_msg}")
            finally:
                api.close()
        except TrapError as exc:
            return ApplyResult(success=False, message=f"RouterOS error: {exc}")
        except (OSError, ConnectionError) as exc:
            return ApplyResult(success=False, message=f"Connection error: {exc}")

    async def _apply_guest(self, api, profile: WifiProfileDTO) -> int:
        guest_sec = "mesh-wifi-guest-sec"
        sec_path = api.path("/interface/wireless/security-profiles")
        existing = list(sec_path.select("name").where("name", guest_sec))
        params = {
            "name": guest_sec,
            "mode": "dynamic-keys",
            "authentication-types": "wpa2-psk",
            "wpa2-pre-shared-key": profile.guest_password,
        }
        if existing:
            sec_path.update(**{".id": existing[0][".id"], **params})
        else:
            sec_path.add(**params)

        applied = 0
        wireless_path = api.path("/interface/wireless")
        for wlan in wireless_path.select(".id", "name", "disabled"):
            name = (wlan.get("name") or "").lower()
            if "guest" not in name:
                continue
            wireless_path.update(
                **{
                    ".id": wlan[".id"],
                    "ssid": profile.guest_ssid,
                    "security-profile": guest_sec,
                    "disabled": "false",
                }
            )
            applied += 1
        return applied

    async def list_clients(self) -> list[ClientInfo]:
        try:
            api = await self._run(self._connect)
            try:
                clients: list[ClientInfo] = []
                online_macs: set[str] = set()
                try:
                    rows = api.path("interface", "wireless", "registration-table").select(
                        "mac-address", "signal-strength", "interface"
                    )
                except TrapError:
                    rows = api.path("interface", "wifi", "registration-table").select(
                        "mac-address", "signal-strength", "interface"
                    )
                for row in rows:
                    mac = row.get("mac-address", "")
                    if mac:
                        online_macs.add(mac.lower())
                    iface = row.get("interface") or ""
                    clients.append(
                        ClientInfo(
                            mac=mac,
                            rssi=parse_rssi(row.get("signal-strength")),
                            online=True,
                            connected_ap=str(iface) if iface else None,
                        )
                    )
                try:
                    leases = api.path("ip", "dhcp-server", "lease").select(
                        "mac-address", "host-name", "address", "active-address", "status"
                    )
                    for lease in leases:
                        mac = lease.get("mac-address", "")
                        if not mac or mac.lower() in online_macs:
                            continue
                        active = lease.get("active-address") or lease.get("address")
                        status = str(lease.get("status", "")).lower()
                        is_online = bool(active) and status in ("bound", "active", "")
                        clients.append(
                            ClientInfo(
                                mac=mac,
                                hostname=lease.get("host-name"),
                                ip=active,
                                online=is_online,
                            )
                        )
                except TrapError:
                    pass
                return clients
            finally:
                api.close()
        except (TrapError, OSError, ConnectionError):
            return []
