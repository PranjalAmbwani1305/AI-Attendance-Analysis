"""In-memory data source: used by tests and for UI demos with SYNTHETIC data only."""
from datetime import date
from typing import Iterable, List, Optional

from app.connectors.base import AttendanceDataSource
from app.domain.models import AttendanceRecord, Employee, SourceHealth


class InMemorySource(AttendanceDataSource):
    name = "in_memory"

    def __init__(self, employees: List[Employee], records: List[AttendanceRecord]):
        self._employees = list(employees)
        self._records = list(records)

    def health(self) -> SourceHealth:
        return SourceHealth(source=self.name, status="ok")

    def list_employees(self, department=None, active_only=True) -> List[Employee]:
        return [e for e in self._employees
                if (department is None or e.department == department) and (e.active or not active_only)]

    def get_attendance(self, start: date, end: date, *, employee_ids: Optional[Iterable[str]] = None,
                       department: Optional[str] = None) -> List[AttendanceRecord]:
        ids = set(employee_ids) if employee_ids is not None else None
        if department is not None:
            dept_ids = {e.employee_id for e in self._employees if e.department == department}
            ids = dept_ids if ids is None else ids & dept_ids
        return [r for r in self._records
                if start <= r.date <= end and (ids is None or r.employee_id in ids)]
