from concurrent.futures import ThreadPoolExecutor

import pytest

from remediation.incidents import Store


def test_recovery_evidence_and_mttr(tmp_path, report):
    url = f"sqlite:///{tmp_path}/incidents.db"
    store = Store(url, 120, False)
    t = report["sampled_at"]
    first = report["findings"][0]
    for offset, duration in [(0, 30), (40, 50)]:
        report["sampled_at"] = t + offset
        events, _ = store.record(report)
        assert events[0]["event"] == "detected"
        for i in [1, 2, 3]:
            sample = dict(
                report,
                state="healthy",
                findings=[],
                healthy_polls=i,
                sampled_at=t + offset + duration + i - 3,
                cleared={first["fault_id"]: "expired"},
            )
            closed, _ = store.record(sample)
            assert bool(closed) == (i == 3)
    store.record(dict(report, sampled_at=t + 100))
    view = Store(url, 120, False).dashboard()
    assert view["summary"] == {"total": 3, "resolved": 2, "mttr": pytest.approx(40)}
    assert view["incidents"][1]["clear_reason"] == "expired"


def test_atomic_reservation_and_interrupted_action(tmp_path, report, monkeypatch):
    monkeypatch.setenv("REMEDIATION_MODE", "local")
    url = f"sqlite:///{tmp_path}/incidents.db"
    store = Store(url, 120, True)
    store.record(report)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(lambda _: store.reserve(1, "reset", "automatic"), range(4))
        )
    assert sum(bool(item) for item in results) == 1
    store = Store(url, 120, True)
    assert store.dashboard()["incidents"][0]["result"] == "interrupted"
    assert not store.reserve(1, "reset", "automatic")


def test_cooldown_across_incidents(tmp_path, report, monkeypatch):
    monkeypatch.setenv("REMEDIATION_MODE", "local")
    monkeypatch.setattr("remediation.runner.run", lambda *_: "succeeded")
    store = Store(f"sqlite:///{tmp_path}/incidents.db", 120, True)
    t = report["sampled_at"]
    store.record(report)
    store.execute(*store.reserve(1, "reset", "automatic"))
    store.record(
        dict(report, state="healthy", findings=[], healthy_polls=3, sampled_at=t + 1)
    )
    store.record(dict(report, sampled_at=t + 2))
    assert not store.reserve(2, "reset", "automatic")
    assert store.dashboard()["incidents"][0]["result"] == "cooldown"
