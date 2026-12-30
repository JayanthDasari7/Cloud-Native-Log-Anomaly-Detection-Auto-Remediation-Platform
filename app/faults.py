"""Fault state lives on one event loop. Only the bounded CPU worker uses a thread."""

import asyncio
import math
from dataclasses import dataclass
from threading import Event, Thread
from time import monotonic
from uuid import uuid4

LATENCY_SECONDS = 1.5


def _load_cpu(stop: Event, deadline: float):
    # At most one worker, with its own deadline even if the event loop stalls.
    while not stop.is_set() and monotonic() < deadline:
        sum(i * i for i in range(10000))


@dataclass(frozen=True)
class Fault:
    kind: str
    id: str
    deadline: float

    def public(self):
        return {
            "kind": self.kind,
            "id": self.id,
            "remaining_seconds": max(0, math.ceil(self.deadline - monotonic())),
        }


class FaultManager:
    def __init__(self, log):
        self.log = log
        self._active = None
        self._timer = None
        self._worker = None
        self._stop = Event()

    @property
    def current(self):
        if self._active and monotonic() >= self._active.deadline:
            self.clear(self._active.id, "expired")
        return self._active

    def start(self, kind, ttl):
        if self.current:
            raise ValueError("A fault is already active")
        fault = Fault(kind, uuid4().hex, monotonic() + ttl)
        if kind == "cpu":
            self._stop = Event()
            self._worker = Thread(
                target=_load_cpu, args=(self._stop, fault.deadline), daemon=True
            )
            self._worker.start()
        self._active = fault
        self._timer = asyncio.get_running_loop().call_later(
            ttl, self.clear, fault.id, "expired"
        )
        self.log("fault_started", fault=kind, fault_id=fault.id, ttl_seconds=ttl)
        return fault.public()

    def clear(self, fault_id, reason):
        # A delayed recovery request must never cancel a newer simulation.
        if not self._active or fault_id != self._active.id:
            return False
        self._timer.cancel()
        self._stop.set()
        if self._worker:
            self._worker.join(timeout=0.5)
            self._worker = None
        self.log(
            "fault_cleared", fault=self._active.kind, fault_id=fault_id, reason=reason
        )
        self._active = None
        return True
