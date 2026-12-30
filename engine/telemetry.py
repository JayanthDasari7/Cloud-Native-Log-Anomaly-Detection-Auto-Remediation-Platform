"""Poll one workload target using one PromQL snapshot, plus structured Loki events."""

import json
import math
import os
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def request(url, data=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    body = None if data is None else json.dumps(data, allow_nan=False).encode()
    with urlopen(Request(url, body, headers), timeout=3) as response:
        return json.load(response)


def query(window):
    job = 'job="workload"'

    def total(selector):
        return f"sum(increase(work_requests_total{{{selector}}}[{window}s]))"

    requests = total(job)
    failures = total(job + ',status=~"5.."')
    expressions = {
        "scrape": f"min(timestamp(up{{{job}}}))",
        "up": f"min(up{{{job}}})",
        "last": f"max(work_last_completed_timestamp_seconds{{{job}}})",
        "status": f"max(work_last_status{{{job}}})",
        "requests": requests,
        "error": f"{failures} / ({requests} > 0)",
        "latency": f"histogram_quantile(0.95,sum by(le)(rate(work_duration_seconds_bucket{{{job}}}[{window}s])))",
        "cpu": f"max(work_cpu_ratio{{{job}}})",
        "memory": f"max(work_memory_ratio{{{job}}})",
    }
    return " or ".join(
        f'label_replace({expr},"signal","{name}","","")'
        for name, expr in expressions.items()
    )


def metrics(window):
    base = os.environ["PROMETHEUS_URL"].rstrip("/")
    data = request(base + "/api/v1/query?" + urlencode({"query": query(window)}))
    results = {}
    for row in data["data"]["result"]:
        value = float(row["value"][1])
        if math.isfinite(value):
            results[row["metric"]["signal"]] = value
    return results


def events(window):
    base = os.environ["LOKI_URL"].rstrip("/")
    params = {
        "query": '{job="workload"}',
        "start": str(time.time_ns() - window * 10**9),
        "limit": 300,
        "direction": "backward",
    }
    data = request(base + "/loki/api/v1/query_range?" + urlencode(params))
    records = []
    for stream in data["data"]["result"]:
        for ts, line, *_ in stream["values"]:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict):
                records.append((int(ts), record))
    return [row for _, row in sorted(records, key=lambda pair: pair[0], reverse=True)]
