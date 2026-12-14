"""Attendance analytics. Pure functions over canonical models: no SQL, no I/O, no
knowledge of where the data came from.

Business rules (documented so HR can confirm them with the client):
  * A PRESENT record whose check-in is after `late_after` is treated as LATE.
  * A PRESENT record with a known worked duration below `half_day_hours` is HALF_DAY.
  * attendance_rate = (present + late + 0.5*half_day) / (present + late + half_day + absent)
    Approved LEAVE, holidays and weekly offs are excluded from the denominator.
  * late_rate = late / (present + late + half_day)
"""
from collections import defaultdict
from datetime import date
from typing import Dict, Iterable, List, Optional

from pydantic import BaseModel

from app.domain.models import (
    EXPECTED_STATUSES, AttendancePolicy, AttendanceRecord, AttendanceStatus, Employee,
)

S = AttendanceStatus


def effective_status(r: AttendanceRecord, policy: AttendancePolicy) -> AttendanceStatus:
    if r.status == S.PRESENT:
        if r.check_in and r.check_in.time() > policy.late_after:
            return S.LATE
        hours = r.worked_hours
        if hours is not None and hours < policy.half_day_hours:
            return S.HALF_DAY
    return r.status


class Summary(BaseModel):
    total_records: int = 0
    present: int = 0
    late: int = 0
    half_day: int = 0
    absent: int = 0
    leave: int = 0
    holiday: int = 0
    weekly_off: int = 0
    unknown: int = 0
    attendance_rate: Optional[float] = None
    late_rate: Optional[float] = None
    avg_worked_hours: Optional[float] = None


def _rate(num: float, den: float) -> Optional[float]:
    return round(100.0 * num / den, 2) if den else None


def summarize(records: Iterable[AttendanceRecord], policy: AttendancePolicy) -> Summary:
    counts: Dict[AttendanceStatus, int] = defaultdict(int)
    hours: List[float] = []
    n = 0
    for r in records:
        n += 1
        counts[effective_status(r, policy)] += 1
        if (h := r.worked_hours) is not None:
            hours.append(h)
    attended = counts[S.PRESENT] + counts[S.LATE] + counts[S.HALF_DAY]
    expected = sum(counts[s] for s in EXPECTED_STATUSES)
    return Summary(
        total_records=n, present=counts[S.PRESENT], late=counts[S.LATE], half_day=counts[S.HALF_DAY],
        absent=counts[S.ABSENT], leave=counts[S.LEAVE], holiday=counts[S.HOLIDAY],
        weekly_off=counts[S.WEEKLY_OFF], unknown=counts[S.UNKNOWN],
        attendance_rate=_rate(counts[S.PRESENT] + counts[S.LATE] + 0.5 * counts[S.HALF_DAY], expected),
        late_rate=_rate(counts[S.LATE], attended),
        avg_worked_hours=round(sum(hours) / len(hours), 2) if hours else None,
    )


class GroupStats(BaseModel):
    key: str
    name: str = ""
    department: Optional[str] = None
    summary: Summary


def by_employee(records: Iterable[AttendanceRecord], employees: Iterable[Employee],
                policy: AttendancePolicy) -> List[GroupStats]:
    emp = {e.employee_id: e for e in employees}
    groups: Dict[str, List[AttendanceRecord]] = defaultdict(list)
    for r in records:
        groups[r.employee_id].append(r)
    out = []
    for eid, recs in groups.items():
        e = emp.get(eid)
        out.append(GroupStats(key=eid, name=e.name if e else "", department=e.department if e else None,
                              summary=summarize(recs, policy)))
    return sorted(out, key=lambda g: (g.summary.attendance_rate is None, g.summary.attendance_rate or 0, g.key))


def by_department(records: Iterable[AttendanceRecord], employees: Iterable[Employee],
                  policy: AttendancePolicy) -> List[GroupStats]:
    dept_of = {e.employee_id: (e.department or "Unassigned") for e in employees}
    groups: Dict[str, List[AttendanceRecord]] = defaultdict(list)
    for r in records:
        groups[dept_of.get(r.employee_id, "Unassigned")].append(r)
    out = [GroupStats(key=d, name=d, summary=summarize(recs, policy)) for d, recs in groups.items()]
    return sorted(out, key=lambda g: g.key)


class DayPoint(BaseModel):
    date: date
    present: int
    late: int
    absent: int
    attendance_rate: Optional[float]


def daily_trend(records: Iterable[AttendanceRecord], policy: AttendancePolicy) -> List[DayPoint]:
    days: Dict[date, List[AttendanceRecord]] = defaultdict(list)
    for r in records:
        days[r.date].append(r)
    out = []
    for d in sorted(days):
        s = summarize(days[d], policy)
        out.append(DayPoint(date=d, present=s.present + s.half_day, late=s.late, absent=s.absent,
                            attendance_rate=s.attendance_rate))
    return out


class Anomaly(BaseModel):
    type: str  # consecutive_absence | frequent_late
    employee_id: str
    detail: str
    count: int


def detect_anomalies(records: Iterable[AttendanceRecord], policy: AttendancePolicy, *,
                     absent_streak: int = 3, late_threshold: int = 5) -> List[Anomaly]:
    per_emp: Dict[str, List[AttendanceRecord]] = defaultdict(list)
    for r in records:
        per_emp[r.employee_id].append(r)
    found: List[Anomaly] = []
    for eid, recs in per_emp.items():
        recs.sort(key=lambda r: r.date)
        statuses = [effective_status(r, policy) for r in recs]
        run = best = 0
        for st in statuses:
            if st in (S.WEEKLY_OFF, S.HOLIDAY):
                continue  # non-working days neither extend nor break a streak
            run = run + 1 if st == S.ABSENT else 0
            best = max(best, run)
        if best >= absent_streak:
            found.append(Anomaly(type="consecutive_absence", employee_id=eid, count=best,
                                 detail=f"{best} consecutive working days absent"))
        lates = sum(1 for st in statuses if st == S.LATE)
        if lates >= late_threshold:
            found.append(Anomaly(type="frequent_late", employee_id=eid, count=lates,
                                 detail=f"late on {lates} days in the period"))
    return sorted(found, key=lambda a: (-a.count, a.employee_id))
