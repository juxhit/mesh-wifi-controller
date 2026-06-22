from abc import ABC, abstractmethod

from mesh.schemas.dtos import (
    ApplyResult,
    BandConfigDTO,
    ClientInfo,
    DeviceCredentials,
    GuestConfigDTO,
    WifiProfileDTO,
    WirelessConfigDTO,
    WirelessStatus,
)


class DeviceAdapter(ABC):
    """Vendor-specific adapter for Wi-Fi device management."""

    capabilities: set[str] = {"monitor"}

    def __init__(self, credentials: DeviceCredentials) -> None:
        self.credentials = credentials

    def supports(self, capability: str) -> bool:
        return capability in self.capabilities

    @abstractmethod
    async def test_connection(self) -> bool:
        """Return True if device is reachable and credentials are valid."""

    @abstractmethod
    async def get_wireless_status(self) -> WirelessStatus:
        """Return current wireless status from the device."""

    async def get_wireless_config(self) -> WirelessConfigDTO:
        """Read-only full wireless configuration snapshot."""
        status = await self.get_wireless_status()
        bands: list[BandConfigDTO] = []
        if status.current_ssid:
            bands.append(BandConfigDTO(name="primary", band="unknown", ssid=status.current_ssid))
        return WirelessConfigDTO(
            online=status.online,
            model=status.model,
            firmware=status.firmware,
            bands=bands,
            clients_count=status.clients_count,
        )

    @abstractmethod
    async def apply_profile(self, profile: WifiProfileDTO) -> ApplyResult:
        """Apply Wi-Fi profile to the device."""

    async def list_clients(self) -> list[ClientInfo]:
        """Optional: list connected clients."""
        return []
