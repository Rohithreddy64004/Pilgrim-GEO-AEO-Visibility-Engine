from contextlib import asynccontextmanager
import logging
from typing import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.api.routes import public_router, router
from backend.app.config import settings
from backend.app.database import close_store
from backend.app.logging_config import configure_logging
from backend.app.security import rate_limit_requests
from backend.app.services.scheduler import create_scheduler


configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    scheduler = create_scheduler(settings)
    if scheduler is not None:
        scheduler.start()
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=True)
        close_store()


app = FastAPI(
    title="Pilgrim GEO/AEO Visibility Engine",
    description="Customer question intelligence and AI-generated recommendation visibility.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.app_environment == "development" else None,
    redoc_url="/redoc" if settings.app_environment == "development" else None,
    openapi_url="/openapi.json" if settings.app_environment == "development" else None,
)
app.include_router(router)
app.include_router(public_router)
app.middleware("http")(rate_limit_requests)


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "storage_mode": settings.storage_mode,
        "source_provider": settings.source_provider,
        "source_configured": settings.source_provider_configured,
        "groundsocial_configured": settings.groundsocial_configured,
        "gemini_configured": settings.gemini_configured,
        "scheduled_pipeline_enabled": (
            settings.scheduler_owner == "apscheduler"
            and settings.scheduler_enabled
            and settings.allow_metered_operations
            and settings.api_auth_configured
        ),
        "scheduler_owner": settings.scheduler_owner,
        "metered_operations_enabled": settings.allow_metered_operations,
    }


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.app_environment == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Content-Disposition"],
)


@app.exception_handler(RequestValidationError)
async def invalid_request_handler(
    request: Request,
    validation_error: RequestValidationError,
) -> JSONResponse:
    logger.warning(
        "api_request_validation_failed",
        extra={
            "path": request.url.path,
            "exception_type": type(validation_error).__name__,
        },
    )
    return JSONResponse(
        status_code=422,
        content={"detail": "The request did not match the endpoint schema."},
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, error: Exception) -> JSONResponse:
    logger.error(
        "unhandled_api_error",
        extra={
            "path": request.url.path,
            "method": request.method,
            "exception_type": type(error).__name__,
        },
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "The request could not be completed."},
    )
