"""Run with python -m engine.detector. One detector owns the rolling baseline."""

import os
import statistics
import time
from collections import deque
from http.client import HTTPException

from . import alerter, telemetry
from .config import Config
from .root_cause import classify


class Detector:
    def __init__(self, config):
        self.config = config
        self.history = {k: deque(maxlen=config.baseline) for k in config.limits}
        self.streak = {k: 0 for k in config.limits}
        self.last_scrape = 0
        self.last_request = 0
        self.good = 0

    def evaluate(self, metrics, status, logs, now):
        cfg = self.config
        scrape = metrics.get("scrape", 0)
        last = metrics.get("last", 0)
        ttl = max(15, cfg.poll * 2.5)
        available = (
            metrics.get("up") == 1
            and 0 <= now - scrape <= ttl
            and 0 <= now - last <= ttl
        )
        if available and scrape == self.last_scrape:
            return None  # Polls faster than scrapes cannot confirm the same observation twice.
        if (
            not available
            or scrape - self.last_scrape > ttl
            or last <= self.last_request
        ):
            self.good = 0
            self.streak = dict.fromkeys(cfg.limits, 0)
        fresh = available and last > self.last_request and scrape > self.last_scrape
        if fresh:
            self.last_request = last
            self.last_scrape = scrape
        values = {}
        findings = []
        active = status.get("active") if status else None
        for name, limit in cfg.limits.items():
            value = metrics.get(name) if fresh else None
            if (
                name in ("error", "latency")
                and metrics.get("requests", 0) < cfg.minimum
            ):
                value = None
            values[name] = value
            samples = self.history[name]
            score = None
            if value is not None and len(samples) == cfg.baseline:
                sigma = statistics.pstdev(samples)
                if sigma > 1e-9:
                    score = (value - statistics.mean(samples)) / sigma
            # Require material movement as well as a high Z-score for very quiet services.
            static = value is not None and value >= limit
            unusual = (
                score is not None and score >= cfg.z_limit and value >= limit * 0.5
            )
            if not (static or unusual):
                self.streak[name] = 0
                continue
            self.streak[name] += 1
            if self.streak[name] >= cfg.confirm:
                findings.append(
                    dict(
                        signal=name,
                        value=value,
                        limit=limit,
                        method="threshold" if static else "z-score",
                        z=score,
                        **classify(name, active, logs),
                    )
                )
        if not fresh:
            state = "unknown"
        elif any(self.streak.values()) or active:
            state = "degraded"
        elif None in values.values() or not status:
            state = "unknown"
        elif metrics.get("status") != 200:
            state = "degraded"
        else:
            state = "healthy"
            for name, v in values.items():
                self.history[name].append(v)
        self.good = min(cfg.recovery, self.good + 1) if state == "healthy" else 0
        cleared = {
            row.get("fault_id"): row.get("reason")
            for row in logs or []
            if row.get("event") == "fault_cleared"
            and isinstance(row.get("fault_id"), str)
            and row.get("reason") in ("expired", "reset", "shutdown")
        }
        return {
            "sampled_at": now,
            "state": state,
            "values": values,
            "limits": cfg.limits,
            "streaks": self.streak.copy(),
            "healthy_polls": self.good,
            "recovery_required": cfg.recovery,
            "confirmation_required": cfg.confirm,
            "baseline_count": len(self.history["error"]),
            "baseline_required": cfg.baseline,
            "findings": findings,
            "cleared": cleared,
            "logs_available": logs is not None,
            "window": cfg.window,
            "poll": cfg.poll,
        }


def safe(source, fn, fallback):
    try:
        return fn()
    except (
        OSError,
        HTTPException,
        KeyError,
        ValueError,
        TypeError,
        TimeoutError,
    ) as exc:
        print(source, "unavailable:", type(exc).__name__, flush=True)
        return fallback


def main():
    cfg = Config.load()
    detector = Detector(cfg)
    control = os.environ["CONTROL_URL"].rstrip("/")
    app = os.environ["APP_URL"].rstrip("/")
    token = os.environ["CONTROL_TOKEN"]
    if len(token) < 32:
        raise ValueError("Set CONTROL_TOKEN using init_env.py")
    print("Detector started", cfg, flush=True)
    while True:
        start = time.monotonic()
        data = safe("Prometheus", lambda: telemetry.metrics(cfg.window), {})
        logs = safe("Loki", lambda: telemetry.events(max(cfg.window, 60)), None)
        status = safe("Workload", lambda: telemetry.request(app + "/status"), None)
        sample = detector.evaluate(data, status, logs, time.time())
        if sample:
            result = safe(
                "Control",
                lambda sample=sample: telemetry.request(
                    control + "/api/samples", sample, token
                ),
                {},
            )
            for event in result.get("events", []):
                delivered = alerter.notify(event)
                if event["event"] == "detected":
                    safe(
                        "Alert receipt",
                        lambda event=event, delivered=delivered: telemetry.request(
                            f"{control}/api/incidents/{event['id']}/alert",
                            {"delivery": delivered},
                            token,
                        ),
                        None,
                    )
        time.sleep(max(0.1, cfg.poll - (time.monotonic() - start)))


if __name__ == "__main__":
    main()
