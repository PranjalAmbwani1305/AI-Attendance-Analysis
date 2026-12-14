"""Serverless/Vercel behaviour: entrypoint, real client IP, pooling."""
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import make_settings


def _rate_limited_app(trust):
    return create_app(make_settings(trust_forwarded_for=trust, rate_limit_per_minute=10))


def test_forwarded_for_ignored_by_default():
    c = TestClient(_rate_limited_app(False))
    codes = [c.get("/api/v1/auth/me", headers={"X-Forwarded-For": f"9.9.9.{i}"}).status_code for i in range(12)]
    assert 429 in codes  # spoofed XFF must not dodge the limiter


def test_forwarded_for_used_when_trusted():
    c = TestClient(_rate_limited_app(True))
    codes = [c.get("/api/v1/auth/me", headers={"X-Forwarded-For": f"9.9.9.{i}"}).status_code for i in range(12)]
    assert 429 not in codes  # each real client gets its own bucket


def test_serverless_engine_has_no_pool(monkeypatch):
    from sqlalchemy.pool import NullPool
    from app.db.session import make_app_engine
    monkeypatch.setenv("VERCEL", "1")
    assert isinstance(make_app_engine("postgresql+psycopg2://u:p@localhost/db").pool, NullPool)


def test_entrypoint_exposes_asgi_app(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    import importlib, main
    importlib.reload(main)
    assert TestClient(main.app).get("/health/live").json() == {"status": "ok"}
