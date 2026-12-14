from fastapi import APIRouter, Depends, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from app.core.errors import AuthenticationError

router = APIRouter(tags=["ops"])


@router.get("/health/live")
def live():
    """Liveness: the process is up. Never touches dependencies (so orchestrators don't restart-loop)."""
    return {"status": "ok"}


@router.get("/health/ready")
def ready(request: Request, response: Response):
    """Readiness: can we serve traffic? Detail is deliberately minimal (no hosts, no errors)."""
    checks = {}
    try:
        with request.app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["app_database"] = "ok"
    except Exception:
        checks["app_database"] = "error"
    src = request.app.state.data_source.health()
    checks["data_source"] = src.status
    healthy = checks["app_database"] == "ok" and src.status in ("ok", "not_configured")
    response.status_code = 200 if healthy else 503
    return {"status": "ready" if healthy else "not_ready", "checks": checks}


@router.get("/metrics", include_in_schema=False)
def metrics(request: Request):
    token = request.app.state.settings.metrics_token
    if not token:
        return Response(status_code=404)  # disabled unless explicitly enabled
    sent = request.headers.get("authorization", "")
    if sent != f"Bearer {token}":
        raise AuthenticationError("Invalid metrics token")
    return Response(generate_latest(request.app.state.metrics.registry), media_type=CONTENT_TYPE_LATEST)
