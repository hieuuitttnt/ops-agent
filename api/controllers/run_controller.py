from typing import Any

from fastapi import APIRouter, Depends

from api.rate_limiter import RateLimiter
from api.schemas.run_schemas import ApprovalRequest, RunResponse, StartRequest
from api.services.run_service import RunService


def create_run_router(run_service: RunService, rate_limiter: RateLimiter) -> APIRouter:
    router = APIRouter(prefix="/runs")

    # Use "def", not "async def": the harness blocks, and FastAPI runs "def" in a thread.
    # Only new runs are limited, so a human can always read a run and decide on it.
    @router.post(
        "",
        status_code=201,
        dependencies=[Depends(rate_limiter.check)],
        responses={429: {"description": "Too many new runs"}},
    )
    def start_run(request: StartRequest) -> RunResponse:
        return run_service.start_run(request)

    @router.get("/{run_id}")
    def get_run(run_id: str) -> RunResponse:
        return run_service.get_run(run_id)

    @router.post("/{run_id}/approval")
    def decide(run_id: str, request: ApprovalRequest) -> RunResponse:
        return run_service.decide(run_id, request)

    @router.get("/{run_id}/events")
    def get_events(run_id: str) -> list[dict[str, Any]]:
        return run_service.get_events(run_id)

    return router
