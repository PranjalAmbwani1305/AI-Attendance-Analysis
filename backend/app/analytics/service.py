"""Orchestrates source + analytics + validation. Depends on the AttendanceDataSource
interface only, so swapping the sample DB for the live system changes nothing here."""
import csv
import io
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.analytics import metrics
from app.analytics.forecast import ForecastResult, forecast_rates
from app.connectors.base import AttendanceDataSource
from app.core.cache import TTLCache
from app.core.errors import ValidationFailed
from app.domain.models import AttendancePolicy, AttendanceRecord, Employee
from app.validation.quality import QualityReport, validate_records


class Scope:
    """What the caller is allowed to see. Built from the user's role (see api/deps.py)."""

    def __init__(self, department: Optional[str] = None, employee_id: Optional[str] = None):
        self.department, self.employee_id = department, employee_id

    def key(self) -> Tuple:
        return (self.department, self.employee_id)


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value: Any) -> Any:
    """Neutralise spreadsheet formula injection in exported cells."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


class AttendanceService:
    def __init__(self, source: AttendanceDataSource, policy: AttendancePolicy, *,
                 max_range_days: int = 366, cache_ttl: int = 60):
        self.source, self.policy, self.max_range_days = source, policy, max_range_days
        self._cache = TTLCache(cache_ttl)

    # ---- helpers -----------------------------------------------------------
    def _check_range(self, start: date, end: date) -> None:
        if start > end:
            raise ValidationFailed("start must not be after end")
        if (end - start).days + 1 > self.max_range_days:
            raise ValidationFailed(f"date range must not exceed {self.max_range_days} days")

    def _load(self, start: date, end: date, scope: Scope, department: Optional[str]
              ) -> Tuple[List[AttendanceRecord], List[Employee]]:
        dept = scope.department or department
        if scope.employee_id:
            emps = [e for e in self.source.list_employees(active_only=False) if e.employee_id == scope.employee_id]
            recs = self.source.get_attendance(start, end, employee_ids=[scope.employee_id])
        else:
            emps = self.source.list_employees(department=dept, active_only=False)
            recs = self.source.get_attendance(start, end, department=dept)
        return recs, emps

    def _cached(self, key, fn):
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        value = fn()
        self._cache.set(key, value)
        return value

    # ---- public API ----------------------------------------------------------
    def overview(self, start: date, end: date, scope: Scope, department: Optional[str] = None) -> Dict[str, Any]:
        self._check_range(start, end)

        def build():
            recs, emps = self._load(start, end, scope, department)
            quality = validate_records(recs, emps)
            return {
                "range": {"start": start, "end": end},
                "summary": metrics.summarize(recs, self.policy),
                "by_department": metrics.by_department(recs, emps, self.policy),
                "daily_trend": metrics.daily_trend(recs, self.policy),
                "anomalies": metrics.detect_anomalies(recs, self.policy),
                "data_quality": {"errors": quality.errors, "warnings": quality.warnings},
            }
        return self._cached(("overview", start, end, scope.key(), department), build)

    def employees_report(self, start: date, end: date, scope: Scope, department: Optional[str] = None,
                         limit: int = 100, offset: int = 0):
        self._check_range(start, end)

        def build():
            recs, emps = self._load(start, end, scope, department)
            return metrics.by_employee(recs, emps, self.policy)
        rows = self._cached(("emp", start, end, scope.key(), department), build)
        return {"total": len(rows), "limit": limit, "offset": offset, "items": rows[offset:offset + limit]}

    def forecast(self, scope: Scope, department: Optional[str] = None, *, history_days: int = 90,
                 horizon: int = 7, today: Optional[date] = None) -> ForecastResult:
        today = today or date.today()
        start = today - timedelta(days=history_days - 1)
        self._check_range(start, today)

        def build():
            recs, _ = self._load(start, today, scope, department)
            pts = [(p.date, p.attendance_rate) for p in metrics.daily_trend(recs, self.policy)
                   if p.attendance_rate is not None]
            return forecast_rates(pts, horizon)
        return self._cached(("forecast", start, today, horizon, scope.key(), department), build)

    def quality(self, start: date, end: date, scope: Scope, department: Optional[str] = None) -> QualityReport:
        self._check_range(start, end)
        recs, emps = self._load(start, end, scope, department)
        return validate_records(recs, emps)

    def employees_csv(self, start: date, end: date, scope: Scope, department: Optional[str] = None) -> str:
        self._check_range(start, end)
        recs, emps = self._load(start, end, scope, department)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["employee_id", "name", "department", "present", "late", "half_day", "absent",
                    "leave", "attendance_rate_pct", "late_rate_pct", "avg_worked_hours"])
        for g in metrics.by_employee(recs, emps, self.policy):
            s = g.summary
            w.writerow([csv_safe(x) for x in (g.key, g.name, g.department or "", s.present, s.late, s.half_day,
                                              s.absent, s.leave, s.attendance_rate, s.late_rate, s.avg_worked_hours)])
        return buf.getvalue()
