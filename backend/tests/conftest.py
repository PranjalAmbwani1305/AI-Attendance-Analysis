"""Shared fixtures. ALL data here is synthetic - no client data is ever used in tests."""
import sqlite3
from datetime import date, datetime, time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.connectors.in_memory import InMemorySource
from app.core.config import Settings
from app.core.security import hash_password
from app.db.models import Role, User
from app.domain.models import AttendancePolicy, AttendanceRecord, AttendanceStatus as S, Employee
from app.main import create_app

PASSWORD = "Correct-Horse-9"
POLICY = AttendancePolicy(late_after=time(9, 30), full_day_hours=8, half_day_hours=4)

EMPLOYEES = [
    Employee(employee_id="E1", name="Alice", department="Engineering"),
    Employee(employee_id="E2", name="Bob", department="Engineering"),
    Employee(employee_id="E3", name="Carol", department="Sales"),
    Employee(employee_id="E4", name="Dan", department="Sales", active=False),
]


def dt(d: date, hh: int, mm: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, hh, mm)


def rec(eid, day, status, cin=None, cout=None, raw=None):
    d = date(2026, 11, day)
    return AttendanceRecord(employee_id=eid, date=d, status=status, raw_status=raw or status.value,
                            check_in=dt(d, *cin) if cin else None, check_out=dt(d, *cout) if cout else None)


# Mon 2 Nov .. Fri 6 Nov 2026 (synthetic)
RECORDS = [
    rec("E1", 2, S.PRESENT, (9, 0), (17, 30)), rec("E1", 3, S.PRESENT, (9, 45), (18, 0)),   # E1: 1 late
    rec("E1", 4, S.PRESENT, (9, 0), (17, 0)), rec("E1", 5, S.LEAVE), rec("E1", 6, S.PRESENT, (9, 0), (17, 0)),
    rec("E2", 2, S.ABSENT), rec("E2", 3, S.ABSENT), rec("E2", 4, S.ABSENT),                  # E2: 3-day streak
    rec("E2", 5, S.PRESENT, (9, 0), (17, 0)), rec("E2", 6, S.PRESENT, (9, 0), (12, 0)),      # 3h => half day
    rec("E3", 2, S.PRESENT, (9, 0), (17, 0)), rec("E3", 3, S.PRESENT, (9, 0), (17, 0)),
    rec("E3", 4, S.PRESENT, (9, 0), (17, 0)), rec("E3", 5, S.PRESENT, (9, 0), (17, 0)),
    rec("E3", 6, S.HOLIDAY),
]


@pytest.fixture
def source():
    return InMemorySource(EMPLOYEES, RECORDS)


@pytest.fixture
def sqlite_dump_path(tmp_path):
    """A synthetic 'client sample DB' in SQLite whose schema matches mapping/sample_mapping.yaml."""
    p = tmp_path / "sample.db"
    con = sqlite3.connect(p)
    con.executescript("""
    CREATE TABLE employees (emp_code TEXT PRIMARY KEY, full_name TEXT, department TEXT, is_active INTEGER);
    CREATE TABLE attendance_logs (id INTEGER PRIMARY KEY, emp_code TEXT, work_date TEXT, in_time TEXT, out_time TEXT, status TEXT);
    """)
    for e in EMPLOYEES:
        con.execute("INSERT INTO employees VALUES (?,?,?,?)", (e.employee_id, e.name, e.department, 1 if e.active else 0))
    code = {S.PRESENT: "P", S.ABSENT: "A", S.LEAVE: "LV", S.HOLIDAY: "H", S.LATE: "L", S.HALF_DAY: "HD"}
    for r in RECORDS:
        con.execute("INSERT INTO attendance_logs (emp_code, work_date, in_time, out_time, status) VALUES (?,?,?,?,?)",
                    (r.employee_id, r.date.isoformat(), r.check_in.isoformat(sep=" ") if r.check_in else None,
                     r.check_out.isoformat(sep=" ") if r.check_out else None, code[r.status]))
    con.commit()
    con.close()
    return p


def make_settings(**kw) -> Settings:
    base = dict(app_env="test", secret_key="t" * 40, app_database_url="sqlite://", rate_limit_per_minute=10_000,
                login_rate_limit_per_minute=10_000, cache_ttl_seconds=0)
    base.update(kw)
    return Settings(**base)


def seed_users(app):
    db = app.state.session_factory()
    h = hash_password(PASSWORD)
    for u in (User(username="admin", password_hash=h, role=Role.ADMIN),
              User(username="hr", password_hash=h, role=Role.HR),
              User(username="mgr", password_hash=h, role=Role.MANAGER, department="Engineering"),
              User(username="emp", password_hash=h, role=Role.EMPLOYEE, employee_id="E3")):
        db.add(u)
    db.commit()
    db.close()


@pytest.fixture
def app(source):
    a = create_app(make_settings(), data_source=source)
    seed_users(a)
    return a


@pytest.fixture
def client(app):
    return TestClient(app)


def login(client, username, password=PASSWORD):
    return client.post("/api/v1/auth/login", json={"username": username, "password": password})


@pytest.fixture
def auth(client):
    def _h(username):
        r = login(client, username)
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    return _h


RANGE = {"start": "2026-11-02", "end": "2026-11-06"}
