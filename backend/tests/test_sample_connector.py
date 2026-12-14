from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.connectors.mapping import load_mapping, SampleMapping
from app.connectors.sample_sql import SampleSqlConnector, make_readonly_engine
from app.core.errors import DataSourceUnavailable, MappingError
from app.domain.models import AttendanceStatus as S

MAPPING = "mapping/sample_mapping.yaml"


@pytest.fixture
def conn(sqlite_dump_path):
    return SampleSqlConnector(make_readonly_engine(f"sqlite:///{sqlite_dump_path}"), load_mapping(MAPPING))


def test_health_ok(conn):
    assert conn.health().status == "ok"


def test_list_employees_active_filter(conn):
    assert {e.employee_id for e in conn.list_employees()} == {"E1", "E2", "E3"}
    assert {e.employee_id for e in conn.list_employees(active_only=False)} == {"E1", "E2", "E3", "E4"}
    assert [e.name for e in conn.list_employees(department="Sales")] == ["Carol"]


def test_attendance_range_is_inclusive_and_maps_status(conn):
    recs = conn.get_attendance(date(2026, 11, 2), date(2026, 11, 3))
    assert {r.date.day for r in recs} == {2, 3}
    by = {(r.employee_id, r.date.day): r for r in recs}
    assert by[("E2", 2)].status == S.ABSENT and by[("E1", 2)].status == S.PRESENT
    assert by[("E1", 3)].check_in.hour == 9 and by[("E1", 3)].worked_hours == 8.25


def test_filters_narrow(conn):
    recs = conn.get_attendance(date(2026, 11, 2), date(2026, 11, 6), department="Engineering", employee_ids=["E1"])
    assert {r.employee_id for r in recs} == {"E1"}
    assert conn.get_attendance(date(2026, 11, 2), date(2026, 11, 6), employee_ids=[]) == []


def test_sql_injection_attempt_is_inert(conn):
    evil = "E1' OR '1'='1"
    assert conn.get_attendance(date(2026, 11, 2), date(2026, 11, 6), employee_ids=[evil]) == []
    assert conn.list_employees(department="x' OR '1'='1") == []
    assert len(conn.list_employees()) == 3  # tables intact


def test_connection_is_read_only(sqlite_dump_path):
    engine = make_readonly_engine(f"sqlite:///{sqlite_dump_path}")
    with engine.connect() as c:
        with pytest.raises(OperationalError):
            c.execute(text("DELETE FROM attendance_logs"))


def test_unmapped_status_is_unknown_not_crash(sqlite_dump_path):
    import sqlite3
    con = sqlite3.connect(sqlite_dump_path)
    con.execute("INSERT INTO attendance_logs (emp_code, work_date, status) VALUES ('E1','2026-11-09','ZZ')")
    con.commit(); con.close()
    c = SampleSqlConnector(make_readonly_engine(f"sqlite:///{sqlite_dump_path}"), load_mapping(MAPPING))
    r = c.get_attendance(date(2026, 11, 9), date(2026, 11, 9))
    assert r[0].status == S.UNKNOWN and r[0].raw_status == "ZZ"


def test_status_derived_from_checkin_when_no_status_column(sqlite_dump_path):
    m = load_mapping(MAPPING)
    m.attendance.columns.status = None
    c = SampleSqlConnector(make_readonly_engine(f"sqlite:///{sqlite_dump_path}"), m)
    by = {(r.employee_id, r.date.day): r.status for r in c.get_attendance(date(2026, 11, 2), date(2026, 11, 2))}
    assert by[("E1", 2)] == S.PRESENT and by[("E2", 2)] == S.ABSENT


def test_mapping_to_missing_column_reports_clearly(sqlite_dump_path):
    m = load_mapping(MAPPING)
    m.attendance.columns.date = "no_such_column"
    c = SampleSqlConnector(make_readonly_engine(f"sqlite:///{sqlite_dump_path}"), m)
    with pytest.raises(MappingError, match="no_such_column"):
        c.get_attendance(date(2026, 11, 2), date(2026, 11, 3))
    assert c.health().status == "degraded"


def test_mapping_rejects_unsafe_identifiers(tmp_path):
    bad = tmp_path / "m.yaml"
    bad.write_text("""
employees: {table: "employees; DROP TABLE x", columns: {employee_id: a}}
attendance: {table: t, columns: {employee_id: a, date: d}}
""")
    with pytest.raises(MappingError):
        load_mapping(str(bad))


def test_unreachable_db_is_generic_error_without_credentials():
    url = "mysql+pymysql://reader:SuperSecret@127.0.0.1:1/db"
    c = SampleSqlConnector(make_readonly_engine(url), load_mapping(MAPPING))
    with pytest.raises(DataSourceUnavailable) as e:
        c.list_employees()
    assert "SuperSecret" not in str(e.value) and "reader" not in str(e.value)
    assert c.health().status == "error"
