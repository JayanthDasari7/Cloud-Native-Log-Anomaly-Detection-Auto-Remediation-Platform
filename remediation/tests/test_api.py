from unittest.mock import Mock

import pytest

from remediation import runner


def test_private_writes_public_dashboard(api, report):
    api.headers.pop("Authorization")
    assert api.post("/api/samples", json=report).status_code == 401
    assert (
        api.post("/api/incidents/1/remediate", json={"action": "reset"}).status_code
        == 401
    )
    assert (
        api.post("/api/incidents/1/alert", json={"delivery": "console"}).status_code
        == 401
    )
    assert api.get("/").status_code == 200
    assert api.get("/api/overview").json()["stale"]
    assert api.get("/api/incidents/1").status_code == 404


def test_stale_and_unconfirmed_samples_rejected(api, report):
    for bad in [
        dict(report, sampled_at=100),
        dict(report, streaks={}),
        dict(report, state="healthy"),
    ]:
        assert api.post("/api/samples", json=bad).status_code == 422


def test_actions_are_allowlisted(api, report, monkeypatch):
    execute = Mock(return_value="succeeded")
    monkeypatch.setattr(runner, "run", execute)
    api.app.state.store.auto = False
    api.post("/api/samples", json=report).raise_for_status()
    endpoint = "/api/incidents/1/remediate"
    assert api.post(endpoint, json={"action": "../../bad"}).status_code == 422
    assert api.post(endpoint, json={"action": "scale"}).status_code == 409
    execute.assert_not_called()
    assert api.post(endpoint, json={"action": "reset"}).status_code == 202
    assert api.post(endpoint, json={"action": "reset"}).status_code == 409
    execute.assert_called_once_with("reset", "a" * 32)
    assert api.get("/api/incidents/1").json()["trigger"] == "operator"


@pytest.mark.parametrize("result", ["succeeded", "failed"])
def test_action_alone_does_not_resolve(api, report, monkeypatch, result):
    execute = Mock(return_value=result)
    monkeypatch.setattr(runner, "run", execute)
    data = api.post("/api/samples", json=report).json()
    assert len(data["events"]) == 1
    for delta in [0, 1, 2]:
        data = api.post(
            "/api/samples", json=dict(report, sampled_at=report["sampled_at"] + delta)
        ).json()
        assert not data["events"]
    execute.assert_called_once()
    row = api.get("/api/incidents/1").json()
    assert row["result"] == result and not row["recovered_at"]
    assert len(row["attempts"]) == 1
    assert api.get("/api/overview").json()["summary"]["mttr"] is None
    assert (
        api.post("/api/incidents/1/remediate", json={"action": "reset"}).status_code
        == 409
    )


def test_late_evidence_unlocks_only_matching_reset(api, report, monkeypatch):
    execute = Mock(return_value="succeeded")
    monkeypatch.setattr(runner, "run", execute)
    f = report["findings"][0]
    missing = dict(report, findings=[dict(f, fault_id=None)])
    api.post("/api/samples", json=missing).raise_for_status()
    execute.assert_not_called()
    api.post(
        "/api/samples", json=dict(report, sampled_at=report["sampled_at"] + 1)
    ).raise_for_status()
    execute.assert_called_once_with("reset", f["fault_id"])


def test_k3s_guards(monkeypatch):
    monkeypatch.setenv("REMEDIATION_MODE", "k3s")
    monkeypatch.setenv("ALLOW_SCALE", "true")
    monkeypatch.setenv("WORKLOAD_DB", "sqlite")
    assert runner.allowed("restart", None)
    assert not runner.allowed("scale", None)
    assert not runner.allowed("reset", "a" * 32)
    monkeypatch.setenv("WORKLOAD_DB", "postgresql")
    assert runner.allowed("scale", None)
