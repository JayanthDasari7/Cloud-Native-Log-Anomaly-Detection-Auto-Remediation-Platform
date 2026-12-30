import asyncio
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import database
from .faults import FaultManager
from .metrics import Telemetry
from .routes import router

STATIC = Path(__file__).with_name("static")


async def sample_resources(telemetry):
    while True:
        telemetry.sample()
        await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app):
    state = app.state
    state.enabled = os.getenv("ENABLE_FAULTS", "false").lower() == "true"
    state.tokens = {
        "inject": os.getenv("FAULT_TOKEN", ""),
        "recover": os.getenv("RECOVERY_TOKEN", ""),
    }
    if state.enabled and (
        any(len(v.strip()) < 32 for v in state.tokens.values())
        or len(set(state.tokens.values())) < 2
    ):
        raise ValueError(
            "Enabled simulations require distinct tokens of at least 32 characters"
        )
    state.ttl = int(os.getenv("FAULT_TTL_SECONDS", "180"))
    if not 1 <= state.ttl <= 300:
        raise ValueError("FAULT_TTL_SECONDS must be 1–300")
    cpu = float(os.getenv("CPU_CORES", "1"))
    memory = int(os.getenv("MEMORY_MIB", "256"))
    if not (0 < cpu <= 1024 and memory > 0):
        raise ValueError("Invalid resource budget")
    state.db = database.connect(os.getenv("DATABASE_URL", "sqlite:///app.db"))
    state.telemetry = Telemetry(os.getenv("LOG_DIR"), cpu, memory * 1024**2)
    state.faults = FaultManager(state.telemetry.log)
    sampler = asyncio.create_task(sample_resources(state.telemetry))
    try:
        yield
    finally:
        if fault := state.faults.current:
            state.faults.clear(fault.id, "shutdown")
        sampler.cancel()
        with suppress(asyncio.CancelledError):
            await sampler
        state.telemetry.close()
        state.db.dispose()


def create_app():
    application = FastAPI(title="Workload API", lifespan=lifespan)
    application.include_router(router)
    application.mount("/static", StaticFiles(directory=STATIC), name="static")

    @application.get("/", include_in_schema=False)
    async def index():
        return FileResponse(STATIC / "index.html")

    return application


app = create_app()
