"""Placeholder for the FUTURE live-system connector.

Deliberately contains NO endpoints, credentials, URLs, field names or sample
data: none have been provided by the client. Until an authorised API or
database connection is agreed, every call fails safely with a clear message.

To implement (see docs/CONNECTORS.md):
  1. Receive written authorisation + API/DB documentation + a read-only credential.
  2. Subclass/replace this class, map live fields -> canonical models.
  3. Add its settings to core/config.py and register it in registry.py.
  4. Run tests/test_connector_contract.py against it.
"""
from typing import Iterable, List, Optional

from app.connectors.base import AttendanceDataSource
from app.core.errors import DataSourceUnavailable
from app.domain.models import AttendanceRecord, Employee, SourceHealth

_MSG = "Live attendance system connector is not configured (awaiting client authorisation)"


class LiveSystemConnector(AttendanceDataSource):
    name = "live"

    def health(self) -> SourceHealth:
        return SourceHealth(source=self.name, status="not_configured", detail=_MSG)

    def list_employees(self, department: Optional[str] = None, active_only: bool = True) -> List[Employee]:
        raise DataSourceUnavailable(_MSG)

    def get_attendance(self, start, end, *, employee_ids: Optional[Iterable[str]] = None,
                       department: Optional[str] = None) -> List[AttendanceRecord]:
        raise DataSourceUnavailable(_MSG)
