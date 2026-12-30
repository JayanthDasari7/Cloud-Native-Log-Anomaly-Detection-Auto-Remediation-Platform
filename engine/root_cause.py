"""Use bounded, structured evidence. Never forward arbitrary log lines to actions."""

import re

TITLES = {
    "error": "Elevated 5xx rate",
    "latency": "High response time",
    "cpu": "High CPU usage",
    "memory": "High memory usage",
}
CAUSES = {
    "error": "Server errors in the workload",
    "latency": "Slow workload requests",
    "cpu": "CPU pressure in the application process",
    "memory": "High resident memory in the application process",
}


def classify(name, active, logs):
    cause = CAUSES[name]
    fault_id = None
    if logs is None:
        evidence = "Loki unavailable"
    else:
        work = [row for row in logs if row.get("event") == "work"]
        evidence = f"{len(work)} recent workload logs"
        if name == "error":
            failed = sum(str(row.get("status", "")).startswith("5") for row in work)
            evidence = f"{failed} server errors in {len(work)} recent workload logs"
            if any(row.get("status") == 503 for row in work):
                cause = "Database unavailable during workload requests"
        # A previous expired injection must not authorize an action on another fault.
        if active and active.get("kind") == name and name != "memory":
            key = active.get("id")
            if isinstance(key, str) and re.fullmatch(r"[0-9a-f]{32}", key):
                matches = [
                    row
                    for row in work
                    if row.get("fault_id") == key and row.get("fault") == name
                ]
                if name == "error":
                    matches = [row for row in matches if row.get("status") == 500]
                if matches:
                    fault_id = key
                    cause = {
                        "cpu": "Injected CPU load",
                        "latency": "Injected 1.5 s delay",
                        "error": "Injected HTTP 500 errors",
                    }[name]
                    evidence = f"{len(matches)} matching workload events in Loki"
    return {
        "title": TITLES[name],
        "cause": cause,
        "evidence": evidence,
        "fault_id": fault_id,
    }
