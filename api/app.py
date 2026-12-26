from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from api.controllers.run_controller import create_run_router
from api.rate_limiter import RateLimiter
from api.services.run_service import RunService
from harness.errors import ApprovalError
from harness.harness import Harness
from store.errors import RunNotFound


def create_app(harness: Harness, rate_limiter: RateLimiter | None = None) -> FastAPI:
    app = FastAPI(title="Ops agent")
    run_service = RunService(harness)
    app.include_router(create_run_router(run_service, rate_limiter or RateLimiter()))
    app.add_exception_handler(RunNotFound, handle_run_not_found)
    app.add_exception_handler(ApprovalError, handle_approval_error)
    return app


def handle_run_not_found(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": "run not found"}, status_code=404)


def handle_approval_error(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=409)
