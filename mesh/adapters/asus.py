import re

import httpx
from bs4 import BeautifulSoup

from mesh.adapters.base import DeviceAdapter
from mesh.schemas.dtos import ApplyResult, WifiProfileDTO, WirelessStatus

ASUSWRT_SUPPORTED_HINTS = {"asuswrt", "rt-ax", "rt-ac", "gt-ax", "zenwifi"}


class AsusAdapter(DeviceAdapter):
    capabilities = {"monitor", "apply", "clients", "inspector"}
    """HTTP adapter for ASUS routers running Asuswrt firmware."""

    def __init__(self, credentials) -> None:
        super().__init__(credentials)
        self._token: str | None = None
        self._client: httpx.AsyncClient | None = None

    def _base_url(self) -> str:
        return f"http://{self.credentials.ip}"

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._base_url(),
                timeout=15.0,
                follow_redirects=True,
                verify=False,
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    def _is_supported(self) -> bool:
        hint = (self.credentials.model_hint or "asuswrt").lower()
        return any(s in hint for s in ASUSWRT_SUPPORTED_HINTS)

    async def _login(self) -> bool:
        client = await self._get_client()
        try:
            resp = await client.post(
                "/login.cgi",
                data={
                    "login_authorization": self._encode_basic_auth(),
                },
                headers={"Referer": self._base_url()},
            )
            if resp.status_code == 200 and "asus_token" in resp.text:
                match = re.search(r'asus_token\s*=\s*["\']([^"\']+)["\']', resp.text)
                if match:
                    self._token = match.group(1)
                    return True
            resp2 = await client.post(
                "/login.cgi",
                data={
                    "group_id": "",
                    "action_mode": "",
                    "action_script": "",
                    "action_wait": "5",
                    "current_page": "Main_Login.asp",
                    "next_page": "index.asp",
                    "login_authorization": self._encode_basic_auth(),
                },
            )
            if "asus_token" in resp2.text:
                match = re.search(r'asus_token\s*=\s*["\']([^"\']+)["\']', resp2.text)
                if match:
                    self._token = match.group(1)
                    return True
            return resp2.status_code == 200
        except httpx.HTTPError:
            return False

    def _encode_basic_auth(self) -> str:
        import base64

        creds = f"{self.credentials.username}:{self.credentials.password}"
        return base64.b64encode(creds.encode()).decode()

    async def test_connection(self) -> bool:
        if not self._is_supported():
            return False
        try:
            return await self._login()
        finally:
            await self.close()

    async def get_wireless_status(self) -> WirelessStatus:
        if not self._is_supported():
            return WirelessStatus(online=False)

        try:
            if not await self._login():
                return WirelessStatus(online=False)

            client = await self._get_client()
            resp = await client.get(
                "/appGet.cgi",
                params={"hook": "get_wl0_ssid(),get_wl1_ssid()"},
            )
            ssid_2g = None
            ssid_5g = None
            if resp.status_code == 200:
                text = resp.text
                m2 = re.search(r"wl0_ssid\s*=\s*['\"]([^'\"]+)['\"]", text)
                m5 = re.search(r"wl1_ssid\s*=\s*['\"]([^'\"]+)['\"]", text)
                ssid_2g = m2.group(1) if m2 else None
                ssid_5g = m5.group(1) if m5 else None

            current_ssid = ssid_5g or ssid_2g
            return WirelessStatus(online=True, current_ssid=current_ssid, model=self.credentials.model_hint)
        except httpx.HTTPError:
            return WirelessStatus(online=False)
        finally:
            await self.close()

    async def apply_profile(self, profile: WifiProfileDTO) -> ApplyResult:
        if not self._is_supported():
            hint = self.credentials.model_hint or "unknown"
            return ApplyResult(
                success=False,
                message=f"ASUS model '{hint}' is not in supported whitelist. "
                f"Set model_hint to one of: {', '.join(sorted(ASUSWRT_SUPPORTED_HINTS))}",
            )

        try:
            if not await self._login():
                return ApplyResult(success=False, message="Failed to authenticate with ASUS router")

            client = await self._get_client()
            applied_bands: list[str] = []

            if profile.band_2g:
                ok = await self._apply_band(client, band="wl0", profile=profile)
                if ok:
                    applied_bands.append("2.4GHz")

            if profile.band_5g:
                ok = await self._apply_band(client, band="wl1", profile=profile)
                if ok:
                    applied_bands.append("5GHz")

            if not applied_bands:
                return ApplyResult(success=False, message="No bands selected for apply")

            await client.get("/apply.cgi", params={"action": "apply"})
            return ApplyResult(
                success=True,
                message=f"Applied SSID to {', '.join(applied_bands)}",
            )
        except httpx.HTTPError as exc:
            return ApplyResult(success=False, message=f"HTTP error: {exc}")
        finally:
            await self.close()

    async def _apply_band(self, client: httpx.AsyncClient, band: str, profile: WifiProfileDTO) -> bool:
        auth_mode = "wpapsk" if profile.security.value == "wpa2" else "wpapsk"
        data = {
            f"{band}_ssid": profile.ssid,
            f"{band}_wpa_psk": profile.password,
            f"{band}_auth_mode": auth_mode,
            "action_mode": "apply_new",
            "rc_service": "restart_wireless",
        }
        if self._token:
            data["asus_token"] = self._token
        resp = await client.post("/start_apply.htm", data=data)
        return resp.status_code in (200, 302)
