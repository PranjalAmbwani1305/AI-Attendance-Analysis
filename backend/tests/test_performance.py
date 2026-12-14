import time
from datetime import date, datetime, timedelta

from app.analytics.service import AttendanceService, Scope
from app.connectors.in_memory import InMemorySource
from app.domain.models import AttendanceRecord, AttendanceStatus as S, Employee
from tests.conftest import POLICY, RECORDS, EMPLOYEES


class CountingSource(InMemorySource):
    calls = 0

    def get_attendance(self, *a, **k):
        CountingSource.calls += 1
        return super().get_attendance(*a, **k)


def test_cache_avoids_repeat_source_calls_and_separates_scopes():
    CountingSource.calls = 0
    svc = AttendanceService(CountingSource(EMPLOYEES, RECORDS), POLICY, cache_ttl=60)
    s, e = date(2026, 11, 2), date(2026, 11, 6)
    svc.overview(s, e, Scope()); svc.overview(s, e, Scope())
    assert CountingSource.calls == 1
    svc.overview(s, e, Scope(department="Sales"))  # different scope must not reuse another scope's cache
    assert CountingSource.calls == 2


def test_analytics_scale_200_employees_90_days_under_two_seconds():
    emps = [Employee(employee_id=f"E{i}", name=f"N{i}", department=f"D{i % 10}") for i in range(200)]
    start = date(2026, 8, 1)
    recs = []
    for i in range(200):
        for d in range(90):
            day = start + timedelta(days=d)
            recs.append(AttendanceRecord(employee_id=f"E{i}", date=day, status=S.PRESENT if (i + d) % 9 else S.ABSENT,
                                         check_in=datetime.combine(day, datetime.min.time()).replace(hour=9, minute=(i * d) % 60),
                                         check_out=datetime.combine(day, datetime.min.time()).replace(hour=18)))
    svc = AttendanceService(InMemorySource(emps, recs), POLICY, cache_ttl=0)
    t = time.perf_counter()
    ov = svc.overview(start, start + timedelta(days=89), Scope())
    assert ov["summary"].total_records == 18000
    assert time.perf_counter() - t < 2.0
