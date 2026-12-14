"""Chooses the data source from configuration. The ONLY place that knows all connectors."""
import logging
from pathlib import Path

from app.connectors.base import AttendanceDataSource
from app.connectors.live_stub import LiveSystemConnector
from app.connectors.mapping import load_mapping
from app.connectors.sample_sql import SampleSqlConnector, make_readonly_engine
from app.core.config import Settings
from app.core.errors import DataSourceUnavailable

log = logging.getLogger(__name__)


class _Unconfigured(AttendanceDataSource):
    name = "sample_sql"

    def __init__(self, reason: str):
        self._reason = reason

    def health(self):
        from app.domain.models import SourceHealth
        return SourceHealth(source=self.name, status="not_configured", detail=self._reason)

    def list_employees(self, department=None, active_only=True):
        raise DataSourceUnavailable(self._reason)

    def get_attendance(self, start, end, *, employee_ids=None, department=None):
        raise DataSourceUnavailable(self._reason)


def _resolve(path: str) -> str:
    """Relative paths are tried against the CWD, then the backend directory (CWD is not stable on serverless)."""
    p = Path(path)
    if p.is_absolute() or p.exists():
        return str(p)
    return str(Path(__file__).resolve().parents[2] / p)


def build_data_source(settings: Settings) -> AttendanceDataSource:
    if settings.data_source == "live":
        return LiveSystemConnector()
    if not settings.sample_db_url:
        return _Unconfigured("SAMPLE_DB_URL is not set")
    try:
        mapping = load_mapping(_resolve(settings.sample_mapping_path))
    except Exception as exc:
        log.error("mapping load failed: %s", exc)
        return _Unconfigured("Sample mapping file is missing or invalid")
    return SampleSqlConnector(make_readonly_engine(settings.sample_db_url), mapping)
