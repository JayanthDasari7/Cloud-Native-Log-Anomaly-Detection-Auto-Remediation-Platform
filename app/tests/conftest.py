import secrets

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("ENABLE_FAULTS", "true")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("LOG_DIR", str(tmp_path))
    monkeypatch.setenv("FAULT_TTL_SECONDS", "10")
    tokens = {}
    for name in ("FAULT_TOKEN", "RECOVERY_TOKEN"):
        token = secrets.token_hex(32)
        monkeypatch.setenv(name, token)
        tokens[name] = {"Authorization": f"Bearer {token}"}
    return tokens


@pytest.fixture
def client(credentials):
    with TestClient(create_app()) as connection:
        yield connection
