"""Workload-only metrics and bounded JSON logs. Never log request headers or bodies."""

import json
import logging
import time
from collections import deque
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram


class Telemetry:
    def __init__(self, log_dir, cpu_cores, memory_bytes):
        self.registry = CollectorRegistry()
        self.requests = Counter(
            "work_requests",
            "Completed work by HTTP status",
            ["status"],
            registry=self.registry,
        )
        for status in ("200", "500", "503"):
            self.requests.labels(status)
        self.duration = Histogram(
            "work_duration_seconds",
            "Work latency in seconds",
            buckets=(
                0.001,
                0.003,
                0.005,
                0.01,
                0.025,
                0.05,
                0.1,
                0.25,
                0.5,
                0.75,
                1,
                1.25,
                1.6,
                2,
                3,
                5,
                10,
            ),
            registry=self.registry,
        )
        self.cpu = Gauge(
            "work_cpu_ratio",
            "Process CPU divided by configured cores",
            registry=self.registry,
        )
        self.memory = Gauge(
            "work_memory_ratio",
            "Resident memory divided by memory budget",
            registry=self.registry,
        )
        self.last_work = Gauge(
            "work_last_completed_timestamp_seconds",
            "Time of the latest workload response",
            registry=self.registry,
        )
        self.last_status = Gauge(
            "work_last_status", "Latest workload HTTP status", registry=self.registry
        )
        self.cpu_cores = cpu_cores
        self.memory_bytes = memory_bytes
        self.last_cpu = time.process_time()
        self.last_sample = time.monotonic()
        self.recent = deque(maxlen=60)
        # Keep each app instance and its file handlers isolated.
        self.logger = logging.Logger("workload", logging.INFO)  # noqa: LOG001
        self.logger.addHandler(logging.StreamHandler())
        if log_dir:
            directory = Path(log_dir)
            directory.mkdir(exist_ok=True, parents=True)
            self.logger.addHandler(
                RotatingFileHandler(
                    directory / "events.jsonl", maxBytes=5_000_000, backupCount=3
                )
            )

    def log(self, event, **fields):
        record = dict(timestamp=datetime.now(UTC).isoformat(), event=event, **fields)
        self.logger.info(json.dumps(record, separators=(",", ":")))
        return record

    def observe(self, status, elapsed, fault):
        self.requests.labels(str(status)).inc()
        self.duration.observe(elapsed)
        self.last_status.set(status)
        self.last_work.set_to_current_time()
        self.recent.append(
            self.log(
                "work",
                status=status,
                duration_ms=round(elapsed * 1000, 2),
                fault=fault.kind if fault else None,
                fault_id=fault.id if fault else None,
            )
        )

    def sample(self):
        now, cpu = time.monotonic(), time.process_time()
        usage = (cpu - self.last_cpu) / max(now - self.last_sample, 0.000001)
        self.cpu.set(usage / self.cpu_cores)
        self.last_cpu, self.last_sample = cpu, now
        try:
            status = Path("/proc/self/status").read_text()
            rss_kib = int(status.split("VmRSS:")[1].split()[0])
            self.memory.set(rss_kib * 1024 / self.memory_bytes)
        except (OSError, IndexError, ValueError):
            self.memory.set(float("nan"))

    def close(self):
        for handler in self.logger.handlers:
            handler.close()
