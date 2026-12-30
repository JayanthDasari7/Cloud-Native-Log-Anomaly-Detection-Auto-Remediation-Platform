"""Opt-in integration test for the complete local recovery loop."""

import argparse
import json
import os
import time
from pathlib import Path
from urllib.request import Request, urlopen


def wait_for(fn, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            result = fn()
            if result:
                return result
        except (OSError, ConnectionError):
            pass
        time.sleep(2)
    raise RuntimeError("Timed out waiting for " + fn.__name__)


def main(kind):
    env = Path(__file__).resolve().parents[2] / ".env"
    cfg = dict(
        line.split("=", 1)
        for line in env.read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    cfg.update(os.environ)
    target = "http://127.0.0.1:" + cfg["APP_PORT"]
    control = "http://127.0.0.1:" + cfg["DASHBOARD_PORT"]

    def fetch(url, inject=False):
        req = Request(url)
        if inject:
            req.method = "POST"
            req.add_header("Authorization", "Bearer " + cfg["FAULT_TOKEN"])
        with urlopen(req, timeout=4) as response:
            return json.load(response)

    def ready():
        info = fetch(control + "/api/overview")
        latest = info["latest"]
        return (
            not info["stale"]
            and info["auto"]
            and latest["state"] == "healthy"
            and latest["logs_available"]
            and info["summary"]["total"] == info["summary"]["resolved"]
        )

    wait_for(ready, 100)
    if fetch(target + "/status")["active"]:
        raise RuntimeError("Existing simulation is active")
    fault = fetch(target + "/simulate-" + kind, True)
    print("Injected", kind, fault["id"], flush=True)

    def detected():
        for row in fetch(control + "/api/overview")["incidents"]:
            if row["fault_id"] == fault["id"]:
                return row

    row = wait_for(detected, 75)
    print("Detected", row["id"], row["cause"], row["evidence"], flush=True)

    def recovered():
        current = fetch(control + "/api/incidents/" + str(row["id"]))
        if current["result"] in ("failed", "cooldown", "interrupted"):
            raise RuntimeError("Ansible action " + current["result"])
        if current["recovered_at"]:
            return current

    done = wait_for(recovered, 120)
    assert done["trigger"] == "automatic" and done["action"] == "reset"
    assert done["result"] == "succeeded" and done["alert"] not in ("pending", "failed")
    assert (
        done["detected_at"]
        <= done["started_at"]
        <= done["finished_at"]
        <= done["recovered_at"]
    )
    assert len(done["attempts"]) == 1 and fetch(target + "/status")["active"] is None
    assert fetch(target + "/work")["completed"] > 0
    print(
        "PASS",
        done["alert"],
        "alert, Ansible reset, verified recovery in",
        round(done["recovered_at"] - done["detected_at"], 1),
        "s",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "kind", choices=["error", "latency", "cpu"], default="error", nargs="?"
    )
    main(parser.parse_args().kind)
