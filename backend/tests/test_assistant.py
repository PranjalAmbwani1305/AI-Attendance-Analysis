from datetime import date

from app.ai.assistant import Assistant, parse_period
from app.analytics.service import AttendanceService, Scope
from tests.conftest import POLICY, RANGE

TODAY = date(2026, 11, 6)


def assistant(source):
    return Assistant(AttendanceService(source, POLICY, cache_ttl=0), today_fn=lambda: TODAY)


def test_period_parsing():
    assert parse_period("last 7 days", TODAY) == (date(2026, 10, 31), TODAY)
    assert parse_period("this month", TODAY) == (date(2026, 11, 1), TODAY)
    assert parse_period("last month", TODAY) == (date(2026, 10, 1), date(2026, 10, 31))
    assert parse_period("last week", TODAY) == (date(2026, 10, 26), date(2026, 11, 1))
    assert parse_period("yesterday", TODAY) == (date(2026, 11, 5),) * 2
    assert parse_period("anything", TODAY)[1] == TODAY
    assert parse_period("last 99999 days", TODAY)[0] == date(2025, 11, 6)  # capped to 366 days inclusive


def test_overview_answer_uses_computed_numbers(source):
    a = assistant(source).answer("What is the attendance rate this month?", Scope())
    assert a.intent == "attendance_overview" and "15 records" in a.answer and "%" in a.answer


def test_department_late_absence_anomaly_quality(source):
    ast = assistant(source)
    assert "Best: Sales" in ast.answer("which department is best this month", Scope()).answer
    assert "Alice" in ast.answer("who is late most this month", Scope()).answer
    assert "3 absences" in ast.answer("how many absences this month", Scope()).answer
    assert "E2" in ast.answer("any anomalies this month?", Scope()).answer
    assert ast.answer("data quality this month", Scope()).intent == "data_quality"


def test_assistant_respects_scope(source):
    a = assistant(source).answer("how many absences this month", Scope(employee_id="E3"))
    assert "0 absences" in a.answer


def test_empty_period(source):
    assert "No attendance records" in assistant(source).answer("attendance rate last month", Scope()).answer


def test_assistant_endpoint(client, auth):
    r = client.post("/api/v1/assistant/query", json={"question": "attendance overview last 365 days"}, headers=auth("emp"))
    assert r.status_code == 200 and r.json()["intent"] == "attendance_overview"
    assert client.get("/api/v1/assistant/examples", headers=auth("emp")).json()["examples"]
