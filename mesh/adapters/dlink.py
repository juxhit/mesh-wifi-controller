import re

import httpx
from bs4 import BeautifulSoup

from mesh.adapters.base import DeviceAdapter
from mesh.schemas.dtos import ApplyResult, WifiProfileDTO, WirelessStatus

DLINK_SUPPORTED_HINTS = {"dir", "dap", "dlink", "covr", "eagle"}


class DlinkAdapter(DeviceAdapter):
    """Experimental HTTP adapter for D-Link home routers (monitor-only; apply deprecated)."""

    capabilities = {"monitor"}

    def __init__(self, credentials) -> None:
        super().__init__(credentials)
        self._client: httpx.AsyncClient | None = None
        self._session_cookie: str | None = None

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
        hint = (self.credentials.model_hint or "dlink").lower()
        return any(s in hint for s in DLINK_SUPPORTED_HINTS)

    async def _login_http(self) -> bool:
        client = await self._get_client()
        try:
            resp = await client.get("/")
            soup = BeautifulSoup(resp.text, "html.parser")

            login_paths = ["/login.asp", "/login.html", "/"]
            for path in login_paths:
                data_variants = [
                    {"username": self.credentials.username, "password": self.credentials.password},
                    {"login_name": self.credentials.username, "login_pass": self.credentials.password},
                    {"user": self.credentials.username, "pass": self.credentials.password},
                ]
                for data in data_variants:
                    try:
                        login_resp = await client.post(path, data=data)
                        if login_resp.status_code in (200, 302) and "login" not in login_resp.url.path.lower():
                            return True
                        if "logout" in login_resp.text.lower() or "wireless" in login_resp.text.lower():
                            return True
                    except httpx.HTTPError:
                        continue
            return False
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
                for user_sel in ['input[name="username"]', 'input#username', 'input[name="login_name"]']:
                    if await page.locator(user_sel).count():
                        await page.fill(user_sel, self.credentials.username)
                        break
                for pass_sel in ['input[name="password"]', 'input#password', 'input[name="login_pass"]']:
                    if await page.locator(pass_sel).count():
                        await page.fill(pass_sel, self.credentials.password)
                        break
                await page.click('button[type="submit"], input[type="submit"]')
                await page.wait_for_timeout(3000)
                content = await page.content()
                await browser.close()
                return "logout" in content.lower() or "wireless" in content.lower()
        except Exception:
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
        if not await self._login_http() and not await self._login_playwright():
            return WirelessStatus(online=False)

        try:
            client = await self._get_client()
            for path in ["/wireless.asp", "/wl_security.asp", "/index.asp"]:
                try:
                    resp = await client.get(path)
                    if resp.status_code == 200:
                        soup = BeautifulSoup(resp.text, "html.parser")
                        ssid_input = soup.find("input", {"name": re.compile(r"ssid", re.I)})
                        if ssid_input and ssid_input.get("value"):
                            return WirelessStatus(online=True, current_ssid=ssid_input["value"])
                        match = re.search(r"ssid[^>]*value=[\"']([^\"']+)[\"']", resp.text, re.I)
                        if match:
                            return WirelessStatus(online=True, current_ssid=match.group(1))
                except httpx.HTTPError:
                    continue
            return WirelessStatus(online=True, current_ssid=None)
        except httpx.HTTPError:
            return WirelessStatus(online=False)
        finally:
            await self.close()

    async def apply_profile(self, profile: WifiProfileDTO) -> ApplyResult:
        if not self._is_supported():
            return ApplyResult(
                success=False,
                message="D-Link model not in experimental whitelist. Set model_hint (e.g. dir, dap, covr).",
            )

        logged_in = await self._login_http()
        method = "HTTP"
        if not logged_in:
            logged_in = await self._login_playwright()
            method = "Playwright"

        if not logged_in:
            return ApplyResult(success=False, message="Failed to authenticate with D-Link router")

        try:
            client = await self._get_client()
            form_data_variants = [
                {
                    "ssid": profile.ssid,
                    "pskValue": profile.password,
                    "security": "4",  # WPA2-PSK AES
                    "action": "apply",
                },
                {
                    "wl_ssid": profile.ssid,
                    "wl_wpa_psk": profile.password,
                    "wl_auth_mode": "WPA2PSK",
                },
            ]
            for path in ["/wireless.asp", "/wl_security.asp"]:
                for data in form_data_variants:
                    try:
                        resp = await client.post(path, data=data)
                        if resp.status_code in (200, 302):
                            return ApplyResult(
                                success=True,
                                message=f"Applied via {method} form submit (experimental)",
                            )
                    except httpx.HTTPError:
                        continue

            return ApplyResult(
                success=False,
                message="D-Link apply failed for this model — try Playwright: pip install mesh-wifi-controller[playwright]",
            )
        except httpx.HTTPError as exc:
            return ApplyResult(success=False, message=f"HTTP error: {exc}")
        finally:
            await self.close()
