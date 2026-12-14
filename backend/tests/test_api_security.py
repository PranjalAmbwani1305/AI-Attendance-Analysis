import pytest
from fastapi.testclient import TestClient

from app.analytics.service import csv_safe
from app.connectors.base import AttendanceDataSource
from app.domain.models import AttendanceRecord, Employee, SourceHealth
from app.main import create_app
from tests.conftest import PASSWORD, RANGE, login, make_settings, seed_users

OV = "/api/v1/attendance/overview"


def test_security_headers_and_request_id(client):
    r = client.get("/health/live")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store" and r.headers["x-request-id"]


def test_request_id_is_propagated_only_if_safe(client):
    assert client.get("/health/live", headers={"X-Request-ID": "abc-12345678"}).headers["x-request-id"] == "abc-12345678"
    evil = client.get("/health/live", headers={"X-Request-ID": "x\r\nSet-Cookie: a=b"})
    assert "set-cookie" not in evil.headers


def test_oversized_body_rejected(client):
    r = client.post("/api/v1/auth/login", content=b"x" * 200_000, headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_login_rate_limited(source):
    app = create_app(make_settings(login_rate_limit_per_minute=3), data_source=source)
    seed_users(app)
    c = TestClient(app)
    codes = [login(c, "hr", "bad-password-123").status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]


def test_global_rate_limit(source):
    app = create_app(make_settings(rate_limit_per_minute=10), data_source=source)
    c = TestClient(app)
    codes = [c.get(OV).status_code for _ in range(12)]
    assert 429 in codes
    assert c.get("/health/live").status_code == 200  # health probes are never throttled


def test_input_validation_errors_are_clean(client, auth):
    h = auth("hr")
    assert client.get(OV, params={"start": "not-a-date"}, headers=h).status_code == 422
    r = client.get("/api/v1/attendance/employees", params={**RANGE, "limit": 100000}, headers=h)
    assert r.status_code == 422 and "traceback" not in r.text.lower()
    assert client.get(OV, params={"start": "2026-11-06", "end": "2026-11-02"}, headers=h).status_code == 422
    assert client.get(OV, params={"start": "2020-01-01", "end": "2026-11-02"}, headers=h).status_code == 422  # > max range
    assert client.get(OV, params={**RANGE, "department": "x" * 500}, headers=h).status_code == 422
    assert client.post("/api/v1/assistant/query", json={"question": "x"}, headers=h).status_code == 422
    assert client.post("/api/v1/assistant/query", json={"question": "a" * 600}, headers=h).status_code == 422


def test_sql_injection_in_department_param_is_inert(client, auth):
    r = client.get(OV, params={**RANGE, "department": "x'; DROP TABLE users;--"}, headers=auth("hr"))
    assert r.status_code == 200 and r.json()["summary"]["total_records"] == 0


def test_unhandled_errors_do_not_leak_details(app, auth):
    class Boom(AttendanceDataSource):
        def health(self): return SourceHealth(source="b", status="ok")
        def list_employees(self, department=None, active_only=True): raise RuntimeError("secret-db-host.internal exploded")
        def get_attendance(self, *a, **k): raise RuntimeError("secret-db-host.internal exploded")

    app.state.service.source = Boom()
    c = TestClient(app, raise_server_exceptions=False)
    r = c.get(OV, params=RANGE, headers=auth_for(c, "hr"))
    assert r.status_code == 500
    assert "secret-db-host" not in r.text and r.json()["error"]["code"] == "internal_error"
    assert r.json()["error"]["request_id"]


def auth_for(c, user):
    return {"Authorization": f"Bearer {login(c, user).json()['access_token']}"}


def test_csv_formula_injection_neutralised():
    assert csv_safe("=HYPERLINK(\"http://evil\")") == "'=HYPERLINK(\"http://evil\")"
    assert csv_safe("+1+1").startswith("'") and csv_safe("@SUM(A1)").startswith("'")
    assert csv_safe("Alice") == "Alice" and csv_safe(5) == 5


def test_csv_export_content_and_audit(source, auth):
    source._employees[0] = Employee(employee_id="E1", name="=cmd|' /C calc'!A0", department="Engineering")
    app = create_app(make_settings(), data_source=source)
    seed_users(app)
    c = TestClient(app)
    r = c.get("/api/v1/reports/employees.csv", params=RANGE, headers=auth_for(c, "hr"))
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "'=cmd" in r.text and ",=cmd" not in r.text


def test_untrusted_host_rejected(client):
    assert client.get("/health/live", headers={"Host": "evil.example.com"}).status_code == 400


def test_cors_only_allows_configured_origins(client):
    ok = client.options("/api/v1/auth/login", headers={"Origin": "http://localhost:5173",
                        "Access-Control-Request-Method": "POST"})
    bad = client.options("/api/v1/auth/login", headers={"Origin": "http://evil.example",
                         "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in bad.headers


def test_metrics_disabled_by_default_and_token_protected(source):
    assert TestClient(create_app(make_settings(), data_source=source)).get("/metrics").status_code == 404
    c = TestClient(create_app(make_settings(metrics_token="m" * 24), data_source=source))
    assert c.get("/metrics").status_code == 401
    c.get("/health/live")
    r = c.get("/metrics", headers={"Authorization": "Bearer " + "m" * 24})
    assert r.status_code == 200 and "http_requests_total" in r.text


def test_openapi_exposes_expected_endpoints_and_docs_hidden_in_production(client, source):
    paths = set(client.get("/openapi.json").json()["paths"])
    assert {"/api/v1/auth/login", "/api/v1/attendance/overview", "/api/v1/assistant/query"} <= paths
    prod = make_settings(app_env="production", app_database_url="postgresql+psycopg2://u:p@h/db", cors_origins=["https://x.example"],
                         allowed_hosts=["x.example"])
    c = TestClient(create_app(prod, data_source=source), base_url="https://x.example")
    assert c.get("/docs").status_code == 404 and c.get("/openapi.json").status_code == 404
    assert "strict-transport-security" in c.get("/health/live").headers


def test_access_log_carries_request_id_and_no_sensitive_data(client):
    import logging
    from app.core.logging_config import JsonFormatter, request_id_var

    class Capture(logging.Handler):
        def __init__(self):
            super().__init__()
            self.rows = []

        def emit(self, record):  # runs at log time, inside the request context
            self.rows.append((request_id_var.get(), JsonFormatter().format(record)))

    cap, logger = Capture(), logging.getLogger("app.access")
    logger.addHandler(cap)
    try:
        r = client.post("/api/v1/auth/login", json={"username": "hr", "password": PASSWORD})
    finally:
        logger.removeHandler(cap)
    rid = r.headers["x-request-id"]
    assert cap.rows and all(row_rid == rid for row_rid, _ in cap.rows)
    assert all(PASSWORD not in line and "password" not in line.lower() for _, line in cap.rows)
