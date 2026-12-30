from dataclasses import replace

import pytest

from engine.config import Config
from engine.detector import Detector
from engine.root_cause import classify


def observe(detector, at, **fields):
    metrics = {
        "scrape": at,
        "last": at - 1,
        "up": 1,
        "status": 200,
        "requests": 12,
        "error": 0,
        "cpu": 0.1,
        "latency": 0.1,
        "memory": 0.2,
        **fields,
    }
    return detector.evaluate(metrics, {"active": None}, [], at)


@pytest.mark.parametrize(
    ("signal", "value"),
    [("error", 0.20), ("latency", 1), ("cpu", 0.85), ("memory", 0.85)],
)
def test_three_distinct_polls(signal, value):
    detector = Detector(Config.load())
    for at in (100, 105):
        assert not observe(detector, at, **{signal: value})["findings"]
        assert observe(detector, at, **{signal: value}) is None
    sample = observe(detector, 110, **{signal: value})
    assert sample["state"] == "degraded"
    assert sample["findings"][0]["signal"] == signal
    assert sample["findings"][0]["method"] == "threshold"
    assert sample["baseline_count"] == 0


@pytest.mark.parametrize(
    "invalid", [{"last": 40}, {"scrape": 5}, {"up": 0}, {"requests": 1}, {"last": 104}]
)
def test_stale_and_low_traffic_block_recovery(invalid):
    detector = Detector(Config.load())
    observe(detector, 100)
    observe(detector, 105)
    sample = observe(detector, 110, **invalid)
    assert sample["state"] == "unknown" and sample["healthy_polls"] == 0
    assert observe(detector, 115)["healthy_polls"] == 1


def test_missing_data_interrupts_confirmation():
    detector = Detector(Config.load())
    observe(detector, 100, latency=2)
    observe(detector, 105, latency=2)
    assert detector.evaluate({}, None, None, 110)["state"] == "unknown"
    assert not observe(detector, 115, latency=2)["findings"]
    assert not observe(detector, 140, latency=2)["findings"]


def test_z_score_sees_material_change_below_ceiling():
    detector = Detector(replace(Config.load(), baseline=3))
    for at, v in [(100, 0.09), (105, 0.1), (110, 0.11)]:
        observe(detector, at, latency=v)
    for at in (115, 120, 125):
        sample = observe(detector, at, latency=0.6)
    finding = sample["findings"][0]
    assert finding["method"] == "z-score" and finding["z"] > 3
    assert list(detector.history["latency"]) == [0.09, 0.1, 0.11]


def test_zero_variance_and_small_fluctuations():
    detector = Detector(replace(Config.load(), baseline=3))
    for at in range(100, 130, 5):
        assert observe(detector, at)["state"] == "healthy"
    assert observe(detector, 130, latency=0.2)["state"] == "healthy"
    assert observe(detector, 135, latency=0.4)["state"] == "healthy"


def test_evidence_must_match_current_fault():
    active = {"id": "a" * 32, "kind": "error"}
    log = {"event": "work", "status": 500, "fault": "error", "fault_id": "b" * 32}
    for logs in (None, [], [log]):
        assert classify("error", active, logs)["fault_id"] is None
    log["fault_id"] = active["id"]
    assert classify("error", active, [log])["fault_id"] == active["id"]
    assert classify("cpu", active, [log])["fault_id"] is None
    assert classify("error", None, [log])["fault_id"] is None


def test_reject_invalid_settings(monkeypatch):
    monkeypatch.setenv("CPU_THRESHOLD", "nan")
    with pytest.raises(ValueError):
        Config.load()
