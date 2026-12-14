"""Canonical domain models.

Analytics, AI and API code depend ONLY on these. No connector, SQL, table or
column name is allowed to leak past the connector layer.
"""
from datetime import date, datetime, time
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class AttendanceStatus(str, Enum):
    PRESENT = "present"
    ABSENT = "absent"
    LATE = "late"
    HALF_DAY = "half_day"
    LEAVE = "leave"
    HOLIDAY = "holiday"
    WEEKLY_OFF = "weekly_off"
    UNKNOWN = "unknown"


# Expected-to-work days (rate denominator). Approved LEAVE, holidays and weekly
# offs are excluded so they never count against an employee.
EXPECTED_STATUSES = {
    AttendanceStatus.PRESENT, AttendanceStatus.LATE, AttendanceStatus.HALF_DAY, AttendanceStatus.ABSENT,
}


class Employee(BaseModel):
    employee_id: str
    name: str = ""
    department: Optional[str] = None
    active: bool = True


class AttendanceRecord(BaseModel):
    employee_id: str
    date: date
    status: AttendanceStatus = AttendanceStatus.UNKNOWN
    check_in: Optional[datetime] = None
    check_out: Optional[datetime] = None
    raw_status: Optional[str] = None  # original source value, kept for audit

    @property
    def worked_hours(self) -> Optional[float]:
        if self.check_in and self.check_out and self.check_out >= self.check_in:
            return round((self.check_out - self.check_in).total_seconds() / 3600, 2)
        return None


class SourceHealth(BaseModel):
    source: str
    status: str  # ok | degraded | not_configured | error
    detail: str = ""


class AttendancePolicy(BaseModel):
    late_after: time = time(9, 30)
    full_day_hours: float = Field(8.0, gt=0)
    half_day_hours: float = Field(4.0, gt=0)
