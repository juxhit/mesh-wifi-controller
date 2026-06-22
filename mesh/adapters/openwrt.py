import httpx

from mesh.adapters.base import DeviceAdapter
from mesh.schemas.dtos import ApplyResult, WifiProfileDTO, WirelessStatus


class OpenWrtAdapter(DeviceAdapter):
    capabilities = {"monitor"}
    """Basic HTTP adapter for OpenWrt/LuCI routers."""

    def __init__(self, credentials) -> None:
        super().__init__(credentials)
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=f"http://{self.credentials.ip}",
                timeout=15.0,
                follow_redirects=True,
                verify=False,
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def test_connection(self) -> bool:
        client = await self._get_client()
        paths = ("/cgi-bin/luci/", "/")
        try:
            for path in paths:
                resp = await client.get(path)
                text = resp.text.lower()
                if resp.status_code < 500 and ("openwrt" in text or "luci" in text or "login" in text):
                    return True
            return False
        except httpx.HTTPError:
            return False

    async def get_wireless_status(self) -> WirelessStatus:
        online = await self.test_connection()
        return WirelessStatus(online=online)

    async def apply_profile(self, profile: WifiProfileDTO) -> ApplyResult:
        return ApplyResult(
            success=False,
            message="OpenWrt apply is not implemented yet — device can be monitored",
        )
