"""Opt-in live Compose check. Injects one short error and verifies both Grafana sources."""

import json
import os
import time
from base64 import b64encode
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def settings():
    result = {}
    path = Path(__file__).resolve().parents[2] / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                result[key] = value
    result.update(os.environ)
    return result


def fetch(url, auth=None, post=False):
    headers = {"Authorization": auth} if auth else {}
    request = Request(url, headers=headers, method="POST" if post else "GET")
    with urlopen(request, timeout=5) as response:
        return json.load(response)


def eventually(check, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except (URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(2)
    raise RuntimeError(f"Timed out waiting for {check.__name__}")


def main():
    config = settings()
    app = "http://127.0.0.1:" + config.get("APP_PORT", "8100")
    grafana = "http://127.0.0.1:" + config.get("GRAFANA_PORT", "3001")
    user = config.get("GRAFANA_ADMIN_USER", "admin")
    basic = b64encode(f"{user}:{config['GRAFANA_ADMIN_PASSWORD']}".encode()).decode()
    auth = "Basic " + basic
    proxy = grafana + "/api/datasources/proxy/uid/"

    def dashboard():
        return fetch(grafana + "/api/dashboards/uid/workload-overview", auth)[
            "dashboard"
        ]["panels"]

    def metric(query):
        result = fetch(
            proxy + "workload-prom/api/v1/query?" + urlencode({"query": query}), auth
        )
        return sum(float(row["value"][1]) for row in result["data"]["result"])

    def ready():
        return (
            fetch(app + "/ready")["status"] == "ready"
            and metric('up{job="workload"}') == 1
        )

    eventually(dashboard)
    eventually(ready)
    print("PASS  Dashboard provisioned and Prometheus target up")
    if fetch(app + "/status")["active"]:
        raise RuntimeError("An existing simulation is active. Wait for it to finish.")
    fetch(app + "/work")
    errors = 'work_requests_total{job="workload",status="500"}'
    before = metric(errors)
    fault = fetch(
        app + "/simulate-error?seconds=10", "Bearer " + config["FAULT_TOKEN"], True
    )
    try:
        try:
            fetch(app + "/work")
        except HTTPError as error:
            if error.code != 500:
                raise
        else:
            raise RuntimeError("Expected HTTP 500 during the simulation")
    finally:
        fetch(app + "/reset/" + fault["id"], "Bearer " + config["RECOVERY_TOKEN"], True)
    fetch(app + "/work")
    print("PASS  Healthy request, HTTP 500, matching reset and recovery")

    def new_error():
        return metric(errors) > before

    def correlated_log():
        query = '{job="workload", event="work"} |= "' + fault["id"] + '"'
        url = (
            proxy
            + "workload-loki/loki/api/v1/query_range?"
            + urlencode({"query": query})
        )
        streams = fetch(url, auth)["data"]["result"]
        return any(
            json.loads(line)["status"] == 500
            for stream in streams
            for _, line in stream["values"]
        )

    eventually(new_error)
    eventually(correlated_log)
    print("PASS  Grafana can read the 500 counter and matching Loki event")


if __name__ == "__main__":
    main()
