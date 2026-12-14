"""The ONE interface every attendance data source must implement.

Analytics, AI, reports and API code receive an `AttendanceDataSource` and never
know whether it is the sample SQL database, a live API, or a test fake.

Contract (verified by tests/test_connector_contract.py for every connector):
  * read-only: no method may modify the source
  * get_attendance returns records with start <= date <= end (inclusive)
  * employee_ids / department filters narrow, never widen, the result
  * failures raise DataSourceUnavailable (never leak driver errors/credentials)
"""
from abc import ABC, abstractmethod
from datetime import date
from typing import Iterable, List, Optional

from app.domain.models import AttendanceRecord, Employee, SourceHealth


class AttendanceDataSource(ABC):
    name: str = "abstract"

    @abstractmethod
    def health(self) -> SourceHealth: ...

    @abstractmethod
    def list_employees(self, department: Optional[str] = None, active_only: bool = True) -> List[Employee]: ...

    @abstractmethod
    def get_attendance(
        self,
        start: date,
        end: date,
        *,
        employee_ids: Optional[Iterable[str]] = None,
        department: Optional[str] = None,
    ) -> List[AttendanceRecord]: ...

    def close(self) -> None:  # optional cleanup hook
        return None
