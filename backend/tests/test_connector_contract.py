"""Every connector must satisfy the same contract. Add new connectors to `connector` params."""
from datetime import date

import pytest

from app.connectors.live_stub import LiveSystemConnector
from app.connectors.mapping import load_mapping
from app.connectors.sample_sql import SampleSqlConnector, make_readonly_engine
from app.core.errors import DataSourceUnavailable
from tests.conftest import RECORDS

START, END = date(2026, 11, 2), date(2026, 11, 6)


@pytest.fixture(params=["in_memory", "sample_sql"])
def connector(request, source, sqlite_dump_path):
    if request.param == "in_memory":
        return source
    return SampleSqlConnector(make_readonly_engine(f"sqlite:///{sqlite_dump_path}"), load_mapping("mapping/sample_mapping.yaml"))


def key(r):
    return (r.employee_id, r.date, r.status, r.check_in, r.check_out)


def test_returns_canonical_records_within_range(connector):
    got = connector.get_attendance(START, END)
    assert sorted(map(key, got)) == sorted(map(key, RECORDS))


def test_range_is_inclusive_on_both_ends(connector):
    days = {r.date.day for r in connector.get_attendance(date(2026, 11, 3), date(2026, 11, 5))}
    assert days == {3, 4, 5}


def test_filters_only_narrow(connector):
    all_ids = {r.employee_id for r in connector.get_attendance(START, END)}
    sub = {r.employee_id for r in connector.get_attendance(START, END, department="Sales")}
    assert sub == {"E3"} and sub < all_ids
    one = {r.employee_id for r in connector.get_attendance(START, END, department="Sales", employee_ids=["E1"])}
    assert one == set()


def test_employees_have_stable_fields(connector):
    emps = {e.employee_id: e for e in connector.list_employees(active_only=False)}
    assert emps["E1"].department == "Engineering" and emps["E4"].active is False


def test_health_reports_status(connector):
    assert connector.health().status == "ok"


def test_live_stub_fails_safely_and_contains_no_endpoints():
    live = LiveSystemConnector()
    assert live.health().status == "not_configured"
    with pytest.raises(DataSourceUnavailable):
        live.get_attendance(START, END)
    with pytest.raises(DataSourceUnavailable):
        live.list_employees()
    import app.connectors.live_stub as mod
    src = open(mod.__file__).read().lower()
    for forbidden in ("http://", "https://", "password", "api_key", "token ="):
        assert forbidden not in src
