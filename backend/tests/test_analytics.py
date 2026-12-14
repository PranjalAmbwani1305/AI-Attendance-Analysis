from datetime import time

from app.analytics import metrics
from app.domain.models import AttendanceRecord, AttendanceStatus as S
from tests.conftest import EMPLOYEES, POLICY, RECORDS, dt, rec
from datetime import date


def test_present_after_cutoff_becomes_late():
    r = rec("E1", 3, S.PRESENT, (9, 45), (18, 0))
    assert metrics.effective_status(r, POLICY) == S.LATE


def test_present_on_time_stays_present_and_boundary_is_not_late():
    assert metrics.effective_status(rec("E1", 2, S.PRESENT, (9, 30), (17, 30)), POLICY) == S.PRESENT


def test_short_day_becomes_half_day():
    assert metrics.effective_status(rec("E2", 6, S.PRESENT, (9, 0), (12, 0)), POLICY) == S.HALF_DAY


def test_missing_checkout_does_not_force_half_day():
    assert metrics.effective_status(rec("E1", 2, S.PRESENT, (9, 0)), POLICY) == S.PRESENT


def test_summary_counts_and_rates():
    s = metrics.summarize(RECORDS, POLICY)
    assert (s.present, s.late, s.half_day, s.absent, s.leave, s.holiday) == (8, 1, 1, 3, 1, 1)
    # (8 + 1 + 0.5) / (8 + 1 + 1 + 3) = 9.5/13
    assert s.attendance_rate == round(100 * 9.5 / 13, 2)
    assert s.late_rate == round(100 * 1 / 10, 2)


def test_leave_and_holiday_excluded_from_denominator():
    only = [rec("E1", 2, S.PRESENT, (9, 0), (17, 0)), rec("E1", 3, S.LEAVE), rec("E1", 4, S.HOLIDAY)]
    assert metrics.summarize(only, POLICY).attendance_rate == 100.0


def test_empty_input_has_no_rates_not_zero_division():
    s = metrics.summarize([], POLICY)
    assert s.total_records == 0 and s.attendance_rate is None and s.late_rate is None


def test_by_department_and_employee():
    d = {g.key: g.summary for g in metrics.by_department(RECORDS, EMPLOYEES, POLICY)}
    assert set(d) == {"Engineering", "Sales"}
    assert d["Sales"].attendance_rate == 100.0
    e = metrics.by_employee(RECORDS, EMPLOYEES, POLICY)
    assert e[0].key == "E2"  # lowest attendance first


def test_daily_trend_sorted():
    t = metrics.daily_trend(RECORDS, POLICY)
    assert [p.date.day for p in t] == [2, 3, 4, 5, 6]


def test_consecutive_absence_anomaly():
    an = metrics.detect_anomalies(RECORDS, POLICY, absent_streak=3)
    assert [(a.type, a.employee_id, a.count) for a in an] == [("consecutive_absence", "E2", 3)]


def test_weekly_off_does_not_break_absence_streak():
    recs = [rec("E9", 2, S.ABSENT), rec("E9", 3, S.WEEKLY_OFF), rec("E9", 4, S.ABSENT), rec("E9", 5, S.ABSENT)]
    an = metrics.detect_anomalies(recs, POLICY, absent_streak=3)
    assert an and an[0].count == 3


def test_leave_breaks_absence_streak():
    recs = [rec("E9", 2, S.ABSENT), rec("E9", 3, S.LEAVE), rec("E9", 4, S.ABSENT), rec("E9", 5, S.ABSENT)]
    assert metrics.detect_anomalies(recs, POLICY, absent_streak=3) == []


def test_frequent_late_anomaly():
    recs = [AttendanceRecord(employee_id="L", date=date(2026, 11, d), status=S.PRESENT,
                             check_in=dt(date(2026, 11, d), 10), check_out=dt(date(2026, 11, d), 18)) for d in range(2, 7)]
    an = metrics.detect_anomalies(recs, POLICY, late_threshold=5)
    assert an[0].type == "frequent_late" and an[0].count == 5
