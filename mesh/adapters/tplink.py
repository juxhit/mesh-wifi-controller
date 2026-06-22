import re

import httpx
from bs4 import BeautifulSoup

from mesh.adapters.base import DeviceAdapter
from mesh.schemas.dtos import ApplyResult, WifiProfileDTO, WirelessStatus

TPLINK_SUPPORTED_HINTS = {"archer", "deco", "ax", "ac", "tplink"}


class TplinkAdapter(DeviceAdapter):
    """Experimental HTTP adapter for TP-Link home routers (monitor-only; apply deprecated)."""

    capabilities = {"monitor"}

    def __init__(self, credentials) -> None:
        super().__init__(credentials)
        self._client: httpx.AsyncClient | None = None
        self._stok: str | None = None

    def _base_url(self) -> str:
        return f"http://{self.credentials.ip}"

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._base_url(),
                timeout=20.0,
                follow_redirects=True,
                verify=False,
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    def _is_supported(self) -> bool:
        hint = (self.credentials.model_hint or "tplink").lower()
        return any(s in hint for s in TPLINK_SUPPORTED_HINTS)

    async def _login_http(self) -> bool:
        client = await self._get_client()
        try:
            resp = await client.post(
                "/",
                data={
                    "username": self.credentials.username,
                    "password": self.credentials.password,
                },
            )
            if "stok" in str(resp.url):
                match = re.search(r"/stok=([^/]+)/", str(resp.url))
                if match:
                    self._stok = match.group(1)
                    return True

            resp2 = await client.get("/")
            soup = BeautifulSoup(resp2.text, "html.parser")
            form = soup.find("form")
            if form:
                action = form.get("action", "/")
                data = {"username": self.credentials.username, "password": self.credentials.password}
                for inp in form.find_all("input"):
                    name = inp.get("name")
                    if name and name not in data:
                        data[name] = inp.get("value", "")
                login_resp = await client.post(action, data=data)
                if login_resp.status_code == 200:
                    match = re.search(r"stok=([a-f0-9]+)", login_resp.text)
                    if match:
                        self._stok = match.group(1)
                        return True
            return resp.status_code == 200
        except httpx.HTTPError:
            return False

    async def _login_playwright(self) -> bool:
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return False

        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()
                await page.goto(self._base_url(), timeout=15000)
                await page.fill('input[name="username"], input#username', self.credentials.username)
                await page.fill('input[name="password"], input#password', self.credentials.password)
                await page.click('button[type="submit"], input[type="submit"]')
                await page.wait_for_timeout(3000)
                content = await page.content()
                await browser.close()
                match = re.search(r"stok=([a-f0-9]+)", content)
                if match:
                    self._stok = match.group(1)
                    return True
        except Exception:
            return False
        return False

    async def test_connection(self) -> bool:
        if not self._is_supported():
            return False
        try:
            if await self._login_http():
                return True
            return await self._login_playwright()
        finally:
            await self.close()

    async def get_wireless_status(self) -> WirelessStatus:
        if not await self._login_http():
            if not await self._login_playwright():
                return WirelessStatus(online=False)

        try:
            client = await self._get_client()
            if self._stok:
                resp = await client.get(f"/stok={self._stok}/dsite?form=wireless")
                if resp.status_code == 200:
                    match = re.search(r'"ssid"\s*:\s*"([^"]+)"', resp.text)
                    if match:
                        return WirelessStatus(online=True, current_ssid=match.group(1))
            resp = await client.get("/")
            soup = BeautifulSoup(resp.text, "html.parser")
            ssid_input = soup.find("input", {"name": re.compile(r"ssid", re.I)})
            ssid = ssid_input.get("value") if ssid_input else None
            return WirelessStatus(online=True, current_ssid=ssid)
        except httpx.HTTPError:
            return WirelessStatus(online=False)
        finally:
            await self.close()

    async def apply_profile(self, profile: WifiProfileDTO) -> ApplyResult:
        if not self._is_supported():
            return ApplyResult(
                success=False,
                message="TP-Link model not in experimental whitelist. Set model_hint (e.g. archer, deco).",
            )

        logged_in = await self._login_http()
        if not logged_in:
            logged_in = await self._login_playwright()

        if not logged_in:
            return ApplyResult(
                success=False,
                message="Failed to authenticate with TP-Link router (HTTP and Playwright fallback)",
            )

        try:
            client = await self._get_client()
            if self._stok:
                url = f"/stok={self._stok}/dsite"
                data = {
                    "form": "wireless_2g",
                    "operation": "write",
                    "ssid": profile.ssid,
                    "wpa_psk": profile.password,
                    "encryption": "2",  # WPA2-PSK
                }
                resp = await client.post(url, data=data)
                if resp.status_code == 200:
                    return ApplyResult(success=True, message="Applied via TP-Link stok API (experimental)")

            resp = await client.post(
                "/cgi-bin/luci/;stok=/admin/wireless",
                data={
                    "ssid": profile.ssid,
                    "key": profile.password,
                    "wpa_cipher": "aes",
                    "wpa_psk": profile.password,
                },
            )
            if resp.status_code in (200, 302):
                return ApplyResult(success=True, message="Applied via HTTP form (experimental)")

            return ApplyResult(
                success=False,
                message="TP-Link apply failed — model may need Playwright. Install: pip install mesh-wifi-controller[playwright]",
            )
        except httpx.HTTPError as exc:
            return ApplyResult(success=False, message=f"HTTP error: {exc}")
        finally:
            await self.close()
