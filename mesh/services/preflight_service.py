from mesh.schemas.dtos import ApplyPreviewItem


class PreflightService:
    def __init__(self, db) -> None:
        self.db = db

    def build_preflight(
        self, preview: list[ApplyPreviewItem], skip_offline: bool = True
    ) -> dict:
        warnings: list[str] = []
        blocked: list[str] = []
        device_ids: list[int] = []
        for item in preview:
            if not item.can_apply:
                blocked.append(f"{item.device_name}: {item.reason or 'blocked'}")
                continue
            if skip_offline and not item.online:
                warnings.append(f"{item.device_name}: offline — будет пропущено")
                continue
            device_ids.append(item.device_id)
            if item.guest_change:
                warnings.append(f"{item.device_name}: guest Wi-Fi will change")
        return {
            "warnings": warnings,
            "blocked": blocked,
            "device_ids_to_apply": device_ids,
            "ready_count": len(device_ids),
            "total_count": len(preview),
        }
