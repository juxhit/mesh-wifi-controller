from sqlalchemy.orm import Session

from mesh.db.models import WifiProfile
from mesh.schemas.dtos import ProfileCreate, ProfileResponse, ProfileUpdate
from mesh.security.vault import get_vault


def profile_to_response(profile: WifiProfile) -> ProfileResponse:
    return ProfileResponse(
        id=profile.id,
        name=profile.name,
        ssid=profile.ssid,
        band_2g=profile.band_2g,
        band_5g=profile.band_5g,
        security=profile.security,
        is_default=profile.is_default,
        guest_enabled=profile.guest_enabled,
        guest_ssid=profile.guest_ssid,
        created_at=profile.created_at,
    )


class ProfileService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.vault = get_vault()

    def list_profiles(self) -> list[ProfileResponse]:
        profiles = self.db.query(WifiProfile).order_by(WifiProfile.name).all()
        return [profile_to_response(p) for p in profiles]

    def get_profile(self, profile_id: int) -> WifiProfile | None:
        return self.db.query(WifiProfile).filter(WifiProfile.id == profile_id).first()

    def get_default_profile(self) -> WifiProfile | None:
        return self.db.query(WifiProfile).filter(WifiProfile.is_default.is_(True)).first()

    def profile_to_dto(self, profile: WifiProfile):
        from mesh.schemas.dtos import WifiProfileDTO

        guest_password = None
        if profile.guest_password_encrypted:
            guest_password = self.vault.decrypt(profile.guest_password_encrypted)

        return WifiProfileDTO(
            ssid=profile.ssid,
            password=self.vault.decrypt(profile.password_encrypted),
            band_2g=profile.band_2g,
            band_5g=profile.band_5g,
            security=profile.security,
            guest_enabled=profile.guest_enabled,
            guest_ssid=profile.guest_ssid,
            guest_password=guest_password,
        )

    def create_profile(self, data: ProfileCreate) -> ProfileResponse:
        if data.is_default:
            self.db.query(WifiProfile).update({WifiProfile.is_default: False})
        profile = WifiProfile(
            name=data.name,
            ssid=data.ssid,
            password_encrypted=self.vault.encrypt(data.password),
            band_2g=data.band_2g,
            band_5g=data.band_5g,
            security=data.security,
            is_default=data.is_default,
            guest_enabled=data.guest_enabled,
            guest_ssid=data.guest_ssid,
            guest_password_encrypted=self.vault.encrypt(data.guest_password)
            if data.guest_password
            else None,
        )
        self.db.add(profile)
        self.db.commit()
        self.db.refresh(profile)
        return profile_to_response(profile)

    def update_profile(self, profile_id: int, data: ProfileUpdate) -> ProfileResponse | None:
        profile = self.get_profile(profile_id)
        if not profile:
            return None
        if data.is_default:
            self.db.query(WifiProfile).update({WifiProfile.is_default: False})
        if data.name is not None:
            profile.name = data.name
        if data.ssid is not None:
            profile.ssid = data.ssid
        if data.password is not None:
            profile.password_encrypted = self.vault.encrypt(data.password)
        if data.band_2g is not None:
            profile.band_2g = data.band_2g
        if data.band_5g is not None:
            profile.band_5g = data.band_5g
        if data.security is not None:
            profile.security = data.security
        if data.is_default is not None:
            profile.is_default = data.is_default
        if data.guest_enabled is not None:
            profile.guest_enabled = data.guest_enabled
        if data.guest_ssid is not None:
            profile.guest_ssid = data.guest_ssid
        if data.guest_password is not None:
            profile.guest_password_encrypted = self.vault.encrypt(data.guest_password)
        self.db.commit()
        self.db.refresh(profile)
        return profile_to_response(profile)

    def delete_profile(self, profile_id: int) -> bool:
        profile = self.get_profile(profile_id)
        if not profile:
            return False
        self.db.delete(profile)
        self.db.commit()
        return True
