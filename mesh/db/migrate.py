from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from mesh.db.models import Base
from mesh.db.session import engine


def migrate_db() -> None:
    Base.metadata.create_all(bind=engine)
    ini_path = Path(__file__).resolve().parents[2] / "alembic.ini"
    if ini_path.exists():
        alembic_cfg = Config(str(ini_path))
        command.upgrade(alembic_cfg, "head")

    inspector = inspect(engine)
    with engine.begin() as conn:
        if inspector.has_table("devices"):
            cols = {c["name"] for c in inspector.get_columns("devices")}
            if "group_id" not in cols:
                conn.execute(text("ALTER TABLE devices ADD COLUMN group_id INTEGER"))
            if "firmware" not in cols:
                conn.execute(text("ALTER TABLE devices ADD COLUMN firmware VARCHAR(32)"))

        if inspector.has_table("device_states"):
            cols = {c["name"] for c in inspector.get_columns("device_states")}
            if "config_snapshot_json" not in cols:
                conn.execute(text("ALTER TABLE device_states ADD COLUMN config_snapshot_json TEXT"))
            if "config_cached_at" not in cols:
                conn.execute(text("ALTER TABLE device_states ADD COLUMN config_cached_at DATETIME"))
            if "model" not in cols:
                conn.execute(text("ALTER TABLE device_states ADD COLUMN model VARCHAR(128)"))

        if inspector.has_table("wifi_profiles"):
            cols = {c["name"] for c in inspector.get_columns("wifi_profiles")}
            if "guest_enabled" not in cols:
                conn.execute(text("ALTER TABLE wifi_profiles ADD COLUMN guest_enabled BOOLEAN DEFAULT 0 NOT NULL"))
            if "guest_ssid" not in cols:
                conn.execute(text("ALTER TABLE wifi_profiles ADD COLUMN guest_ssid VARCHAR(32)"))
            if "guest_password_encrypted" not in cols:
                conn.execute(text("ALTER TABLE wifi_profiles ADD COLUMN guest_password_encrypted TEXT"))
