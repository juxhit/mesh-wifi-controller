import httpx

from mesh.adapters.base import DeviceAdapter
from mesh.schemas.dtos import ApplyResult, WifiProfileDTO, WirelessStatus


class GenericAdapter(DeviceAdapter):
    capabilities = {"monitor"}
    """Fallback adapter for vendors/firmware without dedicated integration."""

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
        try:
            client = await self._get_client()
            resp = await client.get("/")
            return resp.status_code < 500
        except httpx.HTTPError:
            return False

    async def get_wireless_status(self) -> WirelessStatus:
        return WirelessStatus(online=await self.test_connection())

    async def apply_profile(self, profile: WifiProfileDTO) -> ApplyResult:
        vendor = self.credentials.vendor.value
        firmware = getattr(self.credentials, "firmware", None)
        fw = firmware.value if firmware else "stock"
        return ApplyResult(
            success=False,
            message=f"Apply not supported for {vendor}/{fw} — add device for monitoring only",
        )
