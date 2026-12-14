"""Application factory. Wires settings, DB, data source, middleware, routes, error handlers."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.analytics.service import AttendanceService
from app.api import routes_auth, routes_data, routes_health
from app.connectors.base import AttendanceDataSource
from app.connectors.registry import build_data_source
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging_config import configure_logging, request_id_var
from app.core.middleware import Metrics, RequestContextMiddleware, SlidingWindowLimiter
from app.db.models import Base
from app.db.session import make_app_engine, make_session_factory
from app.domain.models import AttendancePolicy

log = logging.getLogger("app")


def _err(status: int, code: str, message: str, headers=None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, "request_id": request_id_var.get()}},
                        status_code=status, headers=headers)


def create_app(settings: Settings | None = None, data_source: AttendanceDataSource | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    engine = make_app_engine(settings.app_database_url)
    if not settings.is_production and settings.app_database_url.startswith("sqlite"):
        Base.metadata.create_all(engine)  # dev/test convenience ONLY; production uses Alembic
    source = data_source or build_data_source(settings)
    h, m = settings.late_after.split(":")
    from datetime import time
    policy = AttendancePolicy(late_after=time(int(h), int(m)), full_day_hours=settings.full_day_hours,
                              half_day_hours=settings.half_day_hours)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        log.info("startup", extra={"event": "startup"})
        yield
        source.close()
        engine.dispose()
        log.info("shutdown", extra={"event": "shutdown"})

    app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan,
                  docs_url=None if settings.is_production else "/docs",
                  redoc_url=None, openapi_url=None if settings.is_production else "/openapi.json")
    app.state.settings, app.state.engine = settings, engine
    app.state.session_factory = make_session_factory(engine)
    app.state.data_source = source
    app.state.service = AttendanceService(source, policy, max_range_days=settings.max_range_days,
                                          cache_ttl=settings.cache_ttl_seconds)
    app.state.metrics = Metrics()

    # middleware order: last added = outermost
    app.add_middleware(RequestContextMiddleware, settings=settings, limiter=SlidingWindowLimiter(),
                       metrics=app.state.metrics)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
                       allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type"],
                       max_age=600)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        if exc.status_code >= 500:
            log.error("app_error %s", exc.code, extra={"event": "app_error"})
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return _err(exc.status_code, exc.code, exc.message, headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        details = [{"field": ".".join(str(p) for p in e["loc"] if p != "body"), "issue": e["msg"]} for e in exc.errors()]
        body = {"error": {"code": "validation_failed", "message": "Invalid request",
                          "details": details, "request_id": request_id_var.get()}}
        return JSONResponse(body, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        return _err(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.error("unhandled %s", type(exc).__name__, exc_info=True)
        return _err(500, "internal_error", "An unexpected error occurred")  # no details leaked

    app.include_router(routes_health.router)
    app.include_router(routes_auth.router)
    app.include_router(routes_data.router)
    return app


def app_factory() -> FastAPI:  # for `uvicorn app.main:app_factory --factory`
    return create_app()
