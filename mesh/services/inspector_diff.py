from mesh.schemas.dtos import ConfigDiffItem, WirelessConfigDTO
from mesh.db.models import WifiProfile


def _norm(value: str | None) -> str:
    return (value or "").strip().lower()


def build_config_diff(config: WirelessConfigDTO, profile: WifiProfile | None) -> list[ConfigDiffItem]:
    if not profile:
        return []

    diff: list[ConfigDiffItem] = []
    primary_ssids = [b.ssid for b in config.bands if b.enabled and b.ssid]
    device_ssid = primary_ssids[0] if primary_ssids else None
    diff.append(
        ConfigDiffItem(
            field="SSID (main)",
            on_device=device_ssid,
            in_profile=profile.ssid,
            matches=_norm(device_ssid) == _norm(profile.ssid),
        )
    )

    if profile.guest_enabled:
        guest_ssid = config.guest.ssid if config.guest else None
        diff.append(
            ConfigDiffItem(
                field="SSID (guest)",
                on_device=guest_ssid,
                in_profile=profile.guest_ssid,
                matches=_norm(guest_ssid) == _norm(profile.guest_ssid),
            )
        )

    device_2g = any(b.enabled and "2" in b.band for b in config.bands)
    device_5g = any(b.enabled and "5" in b.band for b in config.bands)
    diff.append(
        ConfigDiffItem(
            field="2.4 GHz",
            on_device="on" if device_2g else "off",
            in_profile="on" if profile.band_2g else "off",
            matches=device_2g == profile.band_2g or not config.bands,
        )
    )
    diff.append(
        ConfigDiffItem(
            field="5 GHz",
            on_device="on" if device_5g else "off",
            in_profile="on" if profile.band_5g else "off",
            matches=device_5g == profile.band_5g or not config.bands,
        )
    )

    for band in config.bands:
        if band.security:
            diff.append(
                ConfigDiffItem(
                    field=f"Security ({band.name})",
                    on_device=band.security,
                    in_profile=profile.security.value,
                    matches=profile.security.value in _norm(band.security),
                )
            )
            break

    return diff
