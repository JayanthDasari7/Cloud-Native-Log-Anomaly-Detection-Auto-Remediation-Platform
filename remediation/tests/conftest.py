import secrets
import time

import pytest
from fastapi.testclient import TestClient

from engine.config import Config
from engine.detector import Detector
from remediation.api import app


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROL_TOKEN", secrets.token_hex(32))
    monkeypatch.setenv("RECOVERY_TOKEN", secrets.token_hex(32))
    monkeypatch.setenv("INCIDENT_DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("REMEDIATION_MODE", "local")
    monkeypatch.setenv("AUTO_REMEDIATE", "true")
    monkeypatch.setenv("COOLDOWN_SECONDS", "120")
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + app.state.token
        yield client


@pytest.fixture
def report():
    d = Detector(Config.load())
    now = time.time()

    def make(offset=0, fid="a" * 32):
        at = now + offset
        for i in (2, 1, 0):
            sample = d.evaluate(
                {
                    "error": 0.5,
                    "cpu": 0.15,
                    "memory": 0.25,
                    "latency": 0.1,
                    "up": 1,
                    "last": at - i - 0.5,
                    "scrape": at - i,
                    "requests": 15,
                    "status": 500,
                },
                {"active": {"kind": "error", "id": fid}},
                [{"event": "work", "fault": "error", "status": 500, "fault_id": fid}],
                at - i,
            )
        return sample

    return make()
