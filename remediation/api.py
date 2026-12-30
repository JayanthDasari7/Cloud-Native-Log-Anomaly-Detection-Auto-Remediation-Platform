"""Control token protects every mutation. Dashboard requests are read-only."""

import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, FiniteFloat, PositiveInt

from .incidents import Store

ROOT = Path(__file__).resolve().parents[1] / "dashboard"
Signal = Literal["error", "latency", "cpu", "memory"]


class Finding(BaseModel):
    signal: Signal
    title: str = Field(max_length=100)
    cause: str = Field(max_length=180)
    evidence: str = Field(max_length=180)
    method: Literal["threshold", "z-score"]
    value: FiniteFloat
    limit: FiniteFloat
    z: FiniteFloat | None
    fault_id: str | None = Field(pattern="^[0-9a-f]{32}$")


class Sample(BaseModel):
    sampled_at: FiniteFloat
    state: Literal["unknown", "healthy", "degraded"]
    values: dict[Signal, FiniteFloat | None] = Field(min_length=4)
    limits: dict[Signal, FiniteFloat] = Field(min_length=4)
    streaks: dict[Signal, int]
    healthy_polls: int = Field(ge=0)
    confirmation_required: PositiveInt
    recovery_required: PositiveInt
    baseline_count: int
    baseline_required: PositiveInt
    findings: list[Finding] = Field(max_length=4)
    cleared: dict[str, Literal["reset", "expired", "shutdown"]]
    logs_available: bool
    window: PositiveInt
    poll: PositiveInt


class Action(BaseModel):
    action: Literal["reset", "restart", "scale"]


class Receipt(BaseModel):
    delivery: Literal["console", "webhook", "sns", "failed"]


@asynccontextmanager
async def lifespan(app):
    token = os.getenv("CONTROL_TOKEN", "")
    if len(token.strip()) < 32 or token == os.getenv("RECOVERY_TOKEN"):
        raise ValueError("Set distinct CONTROL_TOKEN and RECOVERY_TOKEN")
    app.state.token = token
    mode = os.getenv("REMEDIATION_MODE", "local")
    if mode not in ("local", "k3s"):
        raise ValueError("Unsupported REMEDIATION_MODE")
    if mode == "local" and len(os.getenv("RECOVERY_TOKEN", "")) < 32:
        raise ValueError("Set RECOVERY_TOKEN")
    app.state.store = Store(
        os.getenv("INCIDENT_DATABASE_URL", "sqlite:///incidents.db"),
        max(0, int(os.getenv("COOLDOWN_SECONDS", "120"))),
        mode == "local" and os.getenv("AUTO_REMEDIATE", "false").lower() == "true",
    )
    yield


app = FastAPI(title="Cloudline control", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


def authenticate(authorization: Annotated[str | None, Header()] = None):
    if not secrets.compare_digest(
        (authorization or "").encode(), ("Bearer " + app.state.token).encode()
    ):
        raise HTTPException(401, "Invalid control token")


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(ROOT / "index.html")


@app.get("/health")
def health():
    return {"status": "ready"}


@app.get("/api/overview")
def overview():
    return dict(
        app.state.store.dashboard(),
        app_port=int(os.getenv("APP_PORT", "8100")),
        grafana_port=int(os.getenv("GRAFANA_PORT", "3001")),
    )


@app.get("/api/incidents/{key}")
def incident(key: int):
    with app.state.store.connect() as db:
        row = db.execute("SELECT * FROM incidents WHERE id=?", (key,)).fetchone()
        if not row:
            raise HTTPException(404, "Unknown incident")
        attempts = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM attempts WHERE incident_id=? ORDER BY id", (key,)
            )
        ]
        return dict(row, attempts=attempts)


@app.post("/api/samples", dependencies=[Depends(authenticate)])
def record(report: Sample, tasks: BackgroundTasks):
    if abs(time.time() - report.sampled_at) > max(15, report.poll * 3):
        raise HTTPException(422, "Stale observation")
    if report.state == "healthy" and (
        report.findings or None in report.values.values()
    ):
        raise HTTPException(422, "Incomplete healthy observation")
    if any(
        report.streaks.get(f.signal, 0) < report.confirmation_required
        for f in report.findings
    ):
        raise HTTPException(422, "Unconfirmed finding")
    store = app.state.store
    events, candidates = store.record(report.model_dump())
    for event in events:
        print("Incident", event["id"], event["event"], event["signal"], flush=True)
    for key in candidates:
        reservation = store.reserve(key, "reset", "automatic")
        if reservation:
            tasks.add_task(store.execute, *reservation)
    return {"events": events}


@app.post("/api/incidents/{key}/alert", dependencies=[Depends(authenticate)])
def receipt(key: int, report: Receipt):
    with app.state.store.connect(True) as db:
        db.execute(
            "UPDATE incidents SET alert=? WHERE id=? AND alert='pending'",
            (report.delivery, key),
        )
    return {"accepted": True}


@app.post(
    "/api/incidents/{key}/remediate",
    status_code=202,
    dependencies=[Depends(authenticate)],
)
def trigger(key: int, request: Action, tasks: BackgroundTasks):
    store = app.state.store
    reservation = store.reserve(key, request.action, "operator")
    if not reservation:
        raise HTTPException(409, "No eligible action for this incident")
    tasks.add_task(store.execute, *reservation)
    return {"id": key, "action": request.action}
