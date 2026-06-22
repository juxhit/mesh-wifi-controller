from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    mesh_secret_key: str = "change-me-generate-a-fernet-key"
    mesh_bind_host: str = "127.0.0.1"
    mesh_bind_port: int = 8000
    mesh_database_url: str = "sqlite:///./mesh.db"
    mesh_redis_url: str = "redis://127.0.0.1:6379/0"
    mesh_sync_interval_seconds: int = 30
    mesh_apply_cooldown_seconds: int = 30
    mesh_sync_concurrency: int = 5
    mesh_worker_concurrency: int = 10
    mesh_circuit_breaker_threshold: int = 3
    mesh_circuit_breaker_ttl_seconds: int = 300
    mesh_inspector_cache_ttl_seconds: int = 60
    mesh_discovery_subnets: str = ""
    mesh_discovery_timeout_seconds: float = 1.5
    mesh_discovery_ports: str = "80,443,8080,8728"
    mesh_discovery_concurrency: int = 50
    mesh_panel_username: str = "admin"
    mesh_panel_password: str = ""
    mesh_api_token: str = ""
    mesh_testing: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
