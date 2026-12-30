"""Validate detector settings once before polling."""

import math
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    limits: dict[str, float]
    poll: int
    window: int
    minimum: int
    baseline: int
    z_limit: float
    confirm: int
    recovery: int

    @classmethod
    def load(cls):
        def number(name, default, upper, cast=int):
            value = cast(os.getenv(name, str(default)))
            if not math.isfinite(value) or not 0 < value <= upper:
                raise ValueError(f"Invalid {name}")
            return value

        limits = {
            "error": number("ERROR_RATE_THRESHOLD", 0.2, 1, float),
            "latency": number("LATENCY_P95_SECONDS", 1, 10, float),
            "cpu": number("CPU_THRESHOLD", 0.85, 1, float),
            "memory": number("MEMORY_THRESHOLD", 0.85, 1, float),
        }
        return cls(
            limits,
            number("POLL_INTERVAL_SECONDS", 5, 60),
            number("WINDOW_SECONDS", 30, 600),
            number("MIN_REQUESTS", 8, 10000),
            number("BASELINE_SAMPLES", 60, 5000),
            number("Z_SCORE_THRESHOLD", 3, 20, float),
            number("CONFIRM_POLLS", 3, 60),
            number("RECOVERY_POLLS", 3, 60),
        )
