from datetime import date

from app.domain.models import AttendanceRecord, AttendanceStatus as S
from app.validation.quality import validate_records
from tests.conftest import EMPLOYEES, RECORDS, dt, rec

TODAY = date(2026, 11, 10)


def codes(report):
    return {i.code for i in report.issues}


def test_clean_data_has_no_errors():
    r = validate_records(RECORDS, EMPLOYEES, today=TODAY)
    assert r.errors == 0 and r.records_checked == len(RECORDS)


def test_duplicates_future_and_unknown_employee():
    d = date(2026, 11, 2)
    recs = [rec("E1", 2, S.PRESENT, (9, 0), (17, 0)), rec("E1", 2, S.PRESENT, (9, 0), (17, 0)),
            AttendanceRecord(employee_id="E1", date=date(2026, 12, 1), status=S.PRESENT),
            rec("ZZ", 2, S.PRESENT, (9, 0), (17, 0))]
    c = codes(validate_records(recs, EMPLOYEES, today=TODAY))
    assert {"duplicate_record", "future_date", "unknown_employee"} <= c


def test_time_problems():
    d = date(2026, 11, 2)
    bad = AttendanceRecord(employee_id="E1", date=d, status=S.PRESENT, check_in=dt(d, 18), check_out=dt(d, 9))
    noout = rec("E2", 3, S.PRESENT, (9, 0))
    long = AttendanceRecord(employee_id="E3", date=d, status=S.PRESENT, check_in=dt(d, 1), check_out=dt(d, 23))
    c = codes(validate_records([bad, noout, long], EMPLOYEES, today=TODAY))
    assert {"checkout_before_checkin", "missing_checkout", "implausible_hours"} <= c


def test_status_problems():
    d = date(2026, 11, 2)
    conflict = AttendanceRecord(employee_id="E1", date=d, status=S.ABSENT, check_in=dt(d, 9))
    unknown = AttendanceRecord(employee_id="E2", date=d, status=S.UNKNOWN, raw_status="ZZ")
    c = codes(validate_records([conflict, unknown], EMPLOYEES, today=TODAY))
    assert {"status_conflict", "unmapped_status"} <= c


def test_issue_cap_sets_truncated():
    many = [rec("E1", 2, S.ABSENT)] * 1  # same key -> single duplicate issue; build many future dates instead
    future = [AttendanceRecord(employee_id="E1", date=date(2027, 1, 1 + i % 28), status=S.PRESENT) for i in range(30)]
    r = validate_records(future, EMPLOYEES, today=TODAY, max_issues=5)
    assert len(r.issues) == 5 and r.truncated
