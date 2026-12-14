"""Question-answering over attendance analytics.

Source-independent: talks only to AttendanceService. Answers are composed from
computed numbers, so the assistant cannot invent figures. It never executes
free-form SQL (no Text-to-SQL) and never calls an LLM in this build.
"""
import re
from datetime import date, timedelta
from typing import Any, Callable, Dict, Tuple

from pydantic import BaseModel

from app.analytics.service import AttendanceService, Scope

SUPPORTED = [
    "What is the overall attendance rate this month?",
    "Which department has the best / worst attendance last month?",
    "Who is late most often in the last 30 days?",
    "How many absences were there last week?",
    "Are there any attendance anomalies?",
    "How is the data quality?",
]


class AssistantAnswer(BaseModel):
    intent: str
    period_start: date
    period_end: date
    answer: str
    data: Dict[str, Any] = {}


def parse_period(q: str, today: date) -> Tuple[date, date]:
    q = q.lower()
    if "yesterday" in q:
        d = today - timedelta(days=1)
        return d, d
    if "today" in q:
        return today, today
    if m := re.search(r"last\s+(\d{1,6})\s+days", q):
        n = max(1, min(int(m.group(1)), 366))
        return today - timedelta(days=n - 1), today
    if "last week" in q:
        start = today - timedelta(days=today.weekday() + 7)
        return start, start + timedelta(days=6)
    if "this week" in q:
        return today - timedelta(days=today.weekday()), today
    if "last month" in q:
        first_this = today.replace(day=1)
        last_prev = first_this - timedelta(days=1)
        return last_prev.replace(day=1), last_prev
    if "this month" in q:
        return today.replace(day=1), today
    return today - timedelta(days=29), today  # default: last 30 days


def _pct(v) -> str:
    return "n/a" if v is None else f"{v:.1f}%"


class Assistant:
    def __init__(self, service: AttendanceService, today_fn: Callable[[], date] = date.today):
        self.service, self.today_fn = service, today_fn

    def answer(self, question: str, scope: Scope) -> AssistantAnswer:
        q = question.lower()
        today = self.today_fn()
        start, end = parse_period(q, today)
        mk = lambda intent, text, data=None: AssistantAnswer(  # noqa: E731
            intent=intent, period_start=start, period_end=end, answer=text, data=data or {})

        if "quality" in q or "data error" in q:
            r = self.service.quality(start, end, scope)
            return mk("data_quality", f"Checked {r.records_checked} records: {r.errors} errors and {r.warnings} warnings.",
                      {"errors": r.errors, "warnings": r.warnings})
        if "anomal" in q or "unusual" in q or "streak" in q or "pattern" in q:
            ov = self.service.overview(start, end, scope)
            an = ov["anomalies"]
            if not an:
                return mk("anomalies", "No attendance anomalies found in this period.")
            top = "; ".join(f"{a.employee_id}: {a.detail}" for a in an[:5])
            return mk("anomalies", f"Found {len(an)} anomalies. Top: {top}.", {"count": len(an)})
        if "department" in q:
            ov = self.service.overview(start, end, scope)
            groups = [g for g in ov["by_department"] if g.summary.attendance_rate is not None]
            if not groups:
                return mk("department_comparison", "No department data available for this period.")
            best = max(groups, key=lambda g: g.summary.attendance_rate)
            worst = min(groups, key=lambda g: g.summary.attendance_rate)
            return mk("department_comparison",
                      f"Best: {best.name} ({_pct(best.summary.attendance_rate)}). "
                      f"Lowest: {worst.name} ({_pct(worst.summary.attendance_rate)}).",
                      {"departments": {g.name: g.summary.attendance_rate for g in groups}})
        if "late" in q:
            rep = self.service.employees_report(start, end, scope, limit=1000)
            ranked = sorted((g for g in rep["items"] if g.summary.late), key=lambda g: -g.summary.late)[:5]
            ov = self.service.overview(start, end, scope)
            if not ranked:
                return mk("lateness", "No late arrivals recorded in this period.")
            names = ", ".join(f"{g.name or g.key} ({g.summary.late})" for g in ranked)
            return mk("lateness", f"Overall late rate is {_pct(ov['summary'].late_rate)}. Most late arrivals: {names}.",
                      {"late_rate": ov["summary"].late_rate})
        if "absen" in q:
            s = self.service.overview(start, end, scope)["summary"]
            return mk("absences", f"{s.absent} absences recorded ({s.leave} approved leave days not counted).",
                      {"absent": s.absent, "leave": s.leave})
        # default: overall attendance
        s = self.service.overview(start, end, scope)["summary"]
        if s.total_records == 0:
            return mk("attendance_overview", "No attendance records found for this period.")
        return mk("attendance_overview",
                  f"Attendance rate is {_pct(s.attendance_rate)} across {s.total_records} records "
                  f"({s.present} present, {s.late} late, {s.half_day} half-day, {s.absent} absent).",
                  s.model_dump())
