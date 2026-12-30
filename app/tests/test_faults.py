import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def test_disabled_by_default(credentials, monkeypatch):
    monkeypatch.delenv("ENABLE_FAULTS")
    with TestClient(create_app()) as client:
        assert (
            client.post("/simulate-cpu", headers=credentials["FAULT_TOKEN"]).status_code
            == 403
        )


@pytest.mark.parametrize("token", ["", "short", "same"])
def test_invalid_credentials_block_startup(credentials, monkeypatch, token):
    if token == "same":
        token = credentials["RECOVERY_TOKEN"]["Authorization"].split()[1]
    monkeypatch.setenv("FAULT_TOKEN", token)
    with pytest.raises(ValueError, match="distinct tokens"), TestClient(create_app()):
        pass


@pytest.mark.parametrize("kind", ["error", "latency", "cpu"])
def test_requires_authentication_and_valid_duration(client, credentials, kind):
    path = f"/simulate-{kind}"
    assert client.get(path).status_code == 405
    assert client.post(path).status_code == 401
    assert client.post(path, headers=credentials["RECOVERY_TOKEN"]).status_code == 401
    for duration in (-1, 0, 11, 301):
        response = client.post(
            path, params={"seconds": duration}, headers=credentials["FAULT_TOKEN"]
        )
        assert response.status_code == 422
    assert client.get("/status").json()["active"] is None


def test_error_isolation_and_scoped_reset(client, credentials):
    inject = credentials["FAULT_TOKEN"]
    recover = credentials["RECOVERY_TOKEN"]
    fault = client.post("/simulate-error", headers=inject).json()
    assert 0 < fault["remaining_seconds"] <= 10
    assert client.post("/simulate-latency", headers=inject).status_code == 409
    assert client.get("/ready").status_code == 200
    assert client.get("/work").status_code == 500
    path = "/reset/" + fault["id"]
    assert client.post(path, headers=inject).status_code == 401
    assert client.post(path, headers=recover).status_code == 200
    assert client.get("/work").json()["completed"] == 1
    newer = client.post("/simulate-error", headers=inject).json()
    assert client.post(path, headers=recover).status_code == 409
    assert client.get("/status").json()["active"]["id"] == newer["id"]


def test_latency(client, credentials):
    client.post(
        "/simulate-latency", headers=credentials["FAULT_TOKEN"]
    ).raise_for_status()
    start = time.perf_counter()
    assert client.get("/work").status_code == 200
    assert time.perf_counter() - start >= 1.45


def test_cpu_expires_automatically(client, credentials):
    client.post(
        "/simulate-cpu?seconds=1", headers=credentials["FAULT_TOKEN"]
    ).raise_for_status()
    worker = client.app.state.faults._worker
    assert worker.is_alive()
    assert client.get("/health").status_code == 200
    worker.join(timeout=3)
    assert not worker.is_alive()
    assert client.get("/status").json()["active"] is None
