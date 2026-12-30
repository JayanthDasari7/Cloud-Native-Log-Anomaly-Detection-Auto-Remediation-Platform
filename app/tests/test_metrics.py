import json

from prometheus_client.parser import text_string_to_metric_families


def test_only_workload_counted(client, credentials):
    for path in ("/ready", "/health", "/metrics", "/status"):
        client.get(path)
    client.get("/work")
    client.post("/simulate-error", headers=credentials["FAULT_TOKEN"])
    client.get("/work")
    response = client.get("/metrics")
    assert response.headers["content-type"].startswith("text/plain")
    metrics = [
        s
        for family in text_string_to_metric_families(response.text)
        for s in family.samples
    ]
    counts = {
        s.labels["status"]: s.value for s in metrics if s.name == "work_requests_total"
    }
    assert counts == {"200": 1, "500": 1, "503": 0}
    assert (
        next(s.value for s in metrics if s.name == "work_duration_seconds_count") == 2
    )
    assert {"work_cpu_ratio", "work_memory_ratio"} <= {s.name for s in metrics}


def test_json_log_correlates_without_tokens(client, credentials, tmp_path):
    fault = client.post("/simulate-error", headers=credentials["FAULT_TOKEN"]).json()
    client.get("/work")
    client.post("/reset/" + fault["id"], headers=credentials["RECOVERY_TOKEN"])
    text = (tmp_path / "events.jsonl").read_text()
    entries = [json.loads(line) for line in text.splitlines()]
    assert [e["event"] for e in entries] == ["fault_started", "work", "fault_cleared"]
    assert entries[1]["status"] == 500
    assert all(e["fault_id"] == fault["id"] for e in entries)
    for credential in credentials.values():
        token = credential["Authorization"].split()[1]
        assert token not in text + client.get("/status").text
