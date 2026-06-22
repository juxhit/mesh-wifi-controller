import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient


@pytest.fixture
def test_key():
    return Fernet.generate_key().decode()


@pytest.fixture
def client(test_key, monkeypatch):
    monkeypatch.setenv("MESH_SECRET_KEY", test_key)
    monkeypatch.setenv("MESH_PANEL_PASSWORD", "")
    monkeypatch.setenv("MESH_TESTING", "true")
    from mesh.config import get_settings
    from mesh.redis_client import reset_memory_store
    from mesh.db.session import init_db

    get_settings.cache_clear()
    reset_memory_store()
    init_db()
    from mesh.main import create_app

    return TestClient(create_app())
