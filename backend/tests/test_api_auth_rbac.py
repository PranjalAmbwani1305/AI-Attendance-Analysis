from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import PASSWORD, RANGE, login, make_settings, seed_users

OV = "/api/v1/attendance/overview"


def test_login_success_returns_token_and_role(client):
    r = login(client, "hr")
    assert r.status_code == 200 and r.json()["role"] == "hr" and r.json()["expires_in"] == 30 * 60


def test_login_failures_are_indistinguishable(client):
    a = login(client, "hr", "wrong-password-1")
    b = login(client, "ghost", "wrong-password-1")
    assert a.status_code == b.status_code == 401
    assert a.json()["error"]["message"] == b.json()["error"]["message"]


def test_lockout_after_repeated_failures(source):
    app = create_app(make_settings(max_failed_logins=3, lockout_minutes=5), data_source=source)
    seed_users(app)
    c = TestClient(app)
    for _ in range(3):
        assert login(c, "hr", "bad-password-123").status_code == 401
    r = login(c, "hr", PASSWORD)  # correct password, but locked
    assert r.status_code == 423


def test_requires_token(client):
    assert client.get(OV, params=RANGE).status_code == 401


def test_rejects_tampered_expired_and_wrong_issuer_tokens(client, app):
    s = app.state.settings
    good = login(client, "hr").json()["access_token"]
    assert client.get(OV, params=RANGE, headers={"Authorization": f"Bearer {good}x"}).status_code == 401
    now = datetime.now(timezone.utc)
    expired = jwt.encode({"sub": "2", "iss": s.jwt_issuer, "exp": now - timedelta(minutes=1)}, s.secret_key, algorithm="HS256")
    wrong_iss = jwt.encode({"sub": "2", "iss": "evil", "exp": now + timedelta(minutes=5)}, s.secret_key, algorithm="HS256")
    none_alg = jwt.encode({"sub": "2", "iss": s.jwt_issuer, "exp": now + timedelta(minutes=5)}, key="", algorithm="none")
    for t in (expired, wrong_iss, none_alg):
        assert client.get(OV, params=RANGE, headers={"Authorization": f"Bearer {t}"}).status_code == 401


def test_hr_sees_everything(client, auth):
    r = client.get(OV, params=RANGE, headers=auth("hr"))
    assert r.status_code == 200 and r.json()["summary"]["total_records"] == 15


def test_manager_is_scoped_to_own_department(client, auth):
    r = client.get(OV, params=RANGE, headers=auth("mgr"))
    assert r.json()["summary"]["total_records"] == 10  # Engineering only
    assert client.get(OV, params={**RANGE, "department": "Sales"}, headers=auth("mgr")).status_code == 403
    emps = client.get("/api/v1/attendance/employees", params=RANGE, headers=auth("mgr")).json()
    assert {e["key"] for e in emps["items"]} == {"E1", "E2"}


def test_employee_sees_only_self(client, auth):
    emps = client.get("/api/v1/attendance/employees", params=RANGE, headers=auth("emp")).json()
    assert [e["key"] for e in emps["items"]] == ["E3"]
    assert client.get(OV, params=RANGE, headers=auth("emp")).json()["summary"]["total_records"] == 5


def test_role_restricted_endpoints(client, auth):
    q = "/api/v1/attendance/quality"
    assert client.get(q, params=RANGE, headers=auth("hr")).status_code == 200
    assert client.get(q, params=RANGE, headers=auth("mgr")).status_code == 403
    assert client.get(q, params=RANGE, headers=auth("emp")).status_code == 403
    csv = "/api/v1/reports/employees.csv"
    assert client.get(csv, params=RANGE, headers=auth("mgr")).status_code == 200
    assert client.get(csv, params=RANGE, headers=auth("emp")).status_code == 403
    assert client.get("/api/v1/users", headers=auth("hr")).status_code == 403


def test_admin_user_management_and_validation(client, auth):
    h = auth("admin")
    new = {"username": "newhr", "password": "Another-Pass-77", "role": "hr"}
    assert client.post("/api/v1/users", json=new, headers=h).status_code == 201
    assert client.post("/api/v1/users", json=new, headers=h).status_code == 422          # duplicate
    assert client.post("/api/v1/users", json={**new, "username": "weak", "password": "short1"}, headers=h).status_code == 422
    assert client.post("/api/v1/users", json={**new, "username": "m2", "role": "manager"}, headers=h).status_code == 422
    assert client.post("/api/v1/users", json={**new, "username": "bad name!"}, headers=h).status_code == 422
    assert "password_hash" not in client.get("/api/v1/users", headers=h).text


def test_deactivated_user_token_stops_working(client, auth):
    h_admin, h_emp = auth("admin"), auth("emp")
    uid = next(u["id"] for u in client.get("/api/v1/users", headers=h_admin).json() if u["username"] == "emp")
    assert client.patch(f"/api/v1/users/{uid}", json={"is_active": False}, headers=h_admin).status_code == 200
    assert client.get(OV, params=RANGE, headers=h_emp).status_code == 401
    assert login(client, "emp").status_code == 401


def test_admin_cannot_deactivate_self(client, auth):
    h = auth("admin")
    me = client.get("/api/v1/auth/me", headers=h).json()
    assert client.patch(f"/api/v1/users/{me['id']}", json={"is_active": False}, headers=h).status_code == 422


def test_change_password(client, auth):
    h = auth("hr")
    body = {"current_password": PASSWORD, "new_password": "Brand-New-Pass-42"}
    assert client.post("/api/v1/auth/change-password", json={**body, "current_password": "nope-nope-123"}, headers=h).status_code == 401
    assert client.post("/api/v1/auth/change-password", json={**body, "new_password": "weak"}, headers=h).status_code == 422
    assert client.post("/api/v1/auth/change-password", json=body, headers=h).status_code == 204
    assert login(client, "hr").status_code == 401
    assert login(client, "hr", "Brand-New-Pass-42").status_code == 200


def test_audit_trail_written(client, auth, app):
    login(client, "hr", "bad-password-123")
    auth("hr")
    from sqlalchemy import select
    from app.db.models import AuditLog
    db = app.state.session_factory()
    events = [e.event for e in db.scalars(select(AuditLog))]
    assert "login_failed" in events and "login_ok" in events
