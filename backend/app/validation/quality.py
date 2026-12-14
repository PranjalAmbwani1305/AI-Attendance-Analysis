"""Data-quality validation of records coming from ANY connector.

Live systems are messy. These checks surface problems instead of silently
producing wrong analytics.
"""
from collections import Counter
from datetime import date as Date
from typing import Iterable, List, Optional

from pydantic import BaseModel

from app.domain.models import AttendanceRecord, AttendanceStatus, Employee

MAX_PLAUSIBLE_HOURS = 16.0


class Issue(BaseModel):
    severity: str  # error | warning
    code: str
    employee_id: str
    date: Optional[Date] = None
    message: str


class QualityReport(BaseModel):
    records_checked: int
    errors: int
    warnings: int
    issues: List[Issue]
    truncated: bool = False


def validate_records(records: Iterable[AttendanceRecord], employees: Optional[Iterable[Employee]] = None,
                     *, today: Optional[Date] = None, max_issues: int = 500) -> QualityReport:
    records = list(records)
    today = today or Date.today()
    known = {e.employee_id for e in employees} if employees is not None else None
    issues: List[Issue] = []

    def add(sev, code, r, msg):
        issues.append(Issue(severity=sev, code=code, employee_id=r.employee_id, date=r.date, message=msg))

    dupes = Counter((r.employee_id, r.date) for r in records)
    reported = set()
    for r in records:
        key = (r.employee_id, r.date)
        if dupes[key] > 1 and key not in reported:
            reported.add(key)
            add("error", "duplicate_record", r, f"{dupes[key]} records for the same employee and day")
        if r.date > today:
            add("error", "future_date", r, "attendance recorded for a future date")
        if known is not None and r.employee_id not in known:
            add("warning", "unknown_employee", r, "employee id not found in employee list")
        if r.check_in and r.check_out and r.check_out < r.check_in:
            add("error", "checkout_before_checkin", r, "check-out is earlier than check-in")
        if r.check_in and not r.check_out and r.date < today:
            add("warning", "missing_checkout", r, "check-in without check-out")
        h = r.worked_hours
        if h is not None and h > MAX_PLAUSIBLE_HOURS:
            add("warning", "implausible_hours", r, f"{h} worked hours exceeds {MAX_PLAUSIBLE_HOURS}")
        if r.status == AttendanceStatus.UNKNOWN:
            add("warning", "unmapped_status", r, f"status value {r.raw_status!r} is not mapped")
        if r.status == AttendanceStatus.ABSENT and r.check_in:
            add("error", "status_conflict", r, "marked absent but has a check-in time")
    errors = sum(1 for i in issues if i.severity == "error")
    return QualityReport(records_checked=len(records), errors=errors, warnings=len(issues) - errors,
                         issues=issues[:max_issues], truncated=len(issues) > max_issues)
