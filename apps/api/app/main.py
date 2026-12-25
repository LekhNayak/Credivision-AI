"""The API. Section 15 of the SDD, exported to contracts/openapi.yaml."""

import logging

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy import text
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException

from app.audit.router import router as audit_router
from app.core.config import get_settings
from app.core.db import engine
from app.core.errors import ApiError, conflict
from app.core.logs import RequestLog, setup_logging
from app.core.redis import redis_client
from app.core.schemas import ErrorResponse, HealthView, Ok
from app.entry.public_router import router as public_router
from app.entry.router import router as entry_router
from app.entry.staff_router import router as staff_router
from app.interview.router import internal_router
from app.interview.router import router as interview_router
from app.kyc.router import router as kyc_router
from app.offers.router import router as offers_router
from app.verification.router import router as verification_router

log = logging.getLogger(__name__)
setup_logging()


def _operation_id(route: APIRoute) -> str:
    return route.name


app = FastAPI(
    title="Credivision AI API",
    version="1.0.0",
    description="Demo only. Not a lending service. Use fictional data.",
    generate_unique_id_function=_operation_id,
    responses={
        "4XX": {"model": ErrorResponse, "description": "Request problem"},
        "5XX": {"model": ErrorResponse, "description": "Server or provider problem"},
        422: {"model": ErrorResponse, "description": "Validation error"},
    },
    docs_url="/docs" if get_settings().app_env == "development" else None,
    redoc_url=None,
)
app.add_middleware(RequestLog)

v1 = APIRouter(prefix="/api/v1")
for part in (
    entry_router,
    interview_router,
    verification_router,
    offers_router,
    staff_router,
    kyc_router,
    audit_router,
    public_router,
):
    v1.include_router(part)
app.include_router(v1)
app.include_router(internal_router)


def _error(request: Request, error: ApiError) -> JSONResponse:
    return JSONResponse(
        {
            "error": {
                "code": error.code,
                "message": error.message,
                "request_id": getattr(request.state, "request_id", ""),
                "details": error.details,
            }
        },
        error.status,
    )


@app.exception_handler(ApiError)
def _api_error(request: Request, exc: ApiError) -> JSONResponse:
    return _error(request, exc)


@app.exception_handler(StaleDataError)
def _stale(request: Request, exc: StaleDataError) -> JSONResponse:
    return _error(request, conflict("VERSION_CONFLICT", "This changed elsewhere. Reload it."))


@app.exception_handler(RequestValidationError)
def _invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
    # The rejected input may be personal data, so it is never echoed.
    fields = [{"field": ".".join(map(str, e["loc"])), "type": e["type"]} for e in exc.errors()]
    return _error(
        request, ApiError("VALIDATION_ERROR", "Check the values.", 422, {"fields": fields})
    )


HTTP_CODES = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 413: "TOO_LARGE"}


@app.exception_handler(HTTPException)
def _http(request: Request, exc: HTTPException) -> JSONResponse:
    code = HTTP_CODES.get(exc.status_code, "REQUEST_ERROR")
    return _error(request, ApiError(code, "This request can't be handled.", exc.status_code))


@app.exception_handler(Exception)
def _crash(request: Request, exc: Exception) -> JSONResponse:
    log.error("unhandled", exc_info=exc)
    return _error(request, ApiError("INTERNAL_ERROR", "Something went wrong.", 500))


@app.get("/health/live", tags=["health"])
def health_live() -> Ok:
    return Ok()


@app.get(
    "/health/ready",
    tags=["health"],
    response_model=HealthView,
    responses={503: {"model": HealthView}},
)
def health_ready() -> JSONResponse:
    view = check_health()
    return JSONResponse(view.model_dump(), 200 if view.status == "ok" else 503)


def check_health() -> HealthView:
    checks = {"database": False, "redis": False}
    try:
        with engine().connect() as conn:
            checks["database"] = conn.execute(text("SELECT 1")).scalar_one() == 1
    except Exception:
        log.warning("database health check failed")
    try:
        checks["redis"] = bool(redis_client().ping())
    except Exception:
        log.warning("redis health check failed")
    return HealthView(status="ok" if all(checks.values()) else "degraded", checks=checks)
