import asyncio
import secrets
from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from . import database
from .faults import LATENCY_SECONDS

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


def require_token(role):
    async def check(
        request: Request,
        auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ):
        state = request.app.state
        if not state.enabled:
            raise HTTPException(403, "Fault injection is disabled")
        token = state.tokens[role]
        if not auth or not secrets.compare_digest(
            auth.credentials.encode(), token.encode()
        ):
            raise HTTPException(
                401, "Invalid token", headers={"WWW-Authenticate": "Bearer"}
            )

    return check


@router.get("/health")
async def health():
    return {"status": "alive"}


@router.get("/ready")
def ready(request: Request):
    try:
        return {
            "status": "ready",
            "completed": database.read_count(request.app.state.db),
        }
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable") from None


@router.get("/work")
async def work(request: Request):
    """Execute a database transaction, subject to the current simulation."""
    state = request.app.state
    fault = state.faults.current
    start = perf_counter()
    status = 500
    try:
        if fault and fault.kind == "error":
            raise HTTPException(500, "Simulated workload error")
        if fault and fault.kind == "latency":
            await asyncio.sleep(LATENCY_SECONDS)
        completed = await run_in_threadpool(database.do_work, state.db)
        status = 200
        return {"completed": completed}
    except SQLAlchemyError:
        status = 503
        raise HTTPException(503, "Database unavailable") from None
    finally:
        state.telemetry.observe(status, perf_counter() - start, fault)


@router.get("/metrics", include_in_schema=False)
async def metrics(request: Request):
    return Response(
        generate_latest(request.app.state.telemetry.registry),
        media_type=CONTENT_TYPE_LATEST,
    )


@router.get("/status")
async def status(request: Request):
    state = request.app.state
    current = state.faults.current
    return {
        "enabled": state.enabled,
        "ttl_seconds": state.ttl,
        "active": current.public() if current else None,
        "recent": list(state.telemetry.recent),
    }


def inject(kind):
    async def trigger(
        request: Request, seconds: Annotated[int | None, Query(ge=1, le=300)] = None
    ):
        state = request.app.state
        if seconds and seconds > state.ttl:
            raise HTTPException(422, "Duration exceeds configured limit")
        try:
            return state.faults.start(kind, seconds or state.ttl)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    router.add_api_route(
        f"/simulate-{kind}",
        trigger,
        name=f"Simulate {kind}",
        methods=["POST"],
        dependencies=[Depends(require_token("inject"))],
    )


for kind in ("error", "latency", "cpu"):
    inject(kind)


@router.post("/reset/{fault_id}", dependencies=[Depends(require_token("recover"))])
async def reset(request: Request, fault_id: str):
    if not request.app.state.faults.clear(fault_id, "reset"):
        raise HTTPException(409, "No matching active fault")
    return {"cleared": fault_id}
