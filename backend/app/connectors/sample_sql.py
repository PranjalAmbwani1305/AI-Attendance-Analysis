"""Sample SQL connector (client's MySQL sample database, or any SQLAlchemy URL).

Security properties:
  * READ-ONLY: sessions are put in read-only mode where the dialect supports it,
    and the code only ever builds SELECT statements.
  * All values are bound parameters; identifiers come from the validated mapping
    and are verified against the reflected schema.
  * Driver errors (which can contain hosts/usernames) are logged internally and
    surfaced as a generic DataSourceUnavailable.
"""
import logging
from datetime import date, datetime, time, timedelta
from typing import Iterable, List, Optional

from sqlalchemy import MetaData, Table, create_engine, event, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.connectors.base import AttendanceDataSource
from app.connectors.mapping import SampleMapping
from app.core.errors import DataSourceUnavailable, MappingError, ValidationFailed
from app.domain.models import AttendanceRecord, AttendanceStatus, Employee, SourceHealth

log = logging.getLogger(__name__)
_CHUNK = 1000


def make_readonly_engine(url: str) -> Engine:
    engine = create_engine(url, pool_pre_ping=True, pool_recycle=1800, future=True)

    @event.listens_for(engine, "connect")
    def _read_only(dbapi_conn, _record):  # pragma: no cover - dialect specific
        name = engine.dialect.name
        cur = dbapi_conn.cursor()
        try:
            if name == "sqlite":
                cur.execute("PRAGMA query_only = ON")
            elif name in ("mysql", "mariadb"):
                cur.execute("SET SESSION TRANSACTION READ ONLY")
            elif name == "postgresql":
                cur.execute("SET default_transaction_read_only = on")
        finally:
            cur.close()

    if engine.dialect.name == "oracle":
        # Oracle has no session-level read-only flag: it is per transaction and must be the first statement.
        # The REAL guarantee is still a database account that only has SELECT grants (see docs/OCI.md).
        @event.listens_for(engine, "begin")
        def _oracle_read_only(conn):  # pragma: no cover - needs an Oracle server
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")

    return engine


def _to_datetime(value, day: date) -> Optional[datetime]:
    """Handle DATETIME, TIME (time/timedelta, as MySQL drivers return) and ISO strings."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, time):
        return datetime.combine(day, value)
    if isinstance(value, timedelta):
        return datetime.combine(day, time()) + value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            try:
                return datetime.combine(day, time.fromisoformat(value))
            except ValueError:
                return None
    return None


def _to_date(value) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


class SampleSqlConnector(AttendanceDataSource):
    name = "sample_sql"

    def __init__(self, engine: Engine, mapping: SampleMapping):
        self._engine = engine
        self._m = mapping
        self._emp: Optional[Table] = None
        self._att: Optional[Table] = None
        self._dept: Optional[Table] = None

    # ---- schema binding -------------------------------------------------
    def _bind(self) -> None:
        if self._att is not None:
            return
        md = MetaData()
        try:
            emp = Table(self._m.employees.table, md, schema=self._m.employees.schema_name, autoload_with=self._engine)
            att = Table(self._m.attendance.table, md, schema=self._m.attendance.schema_name, autoload_with=self._engine)
            dept = None
            lk = self._m.employees.department_lookup
            if lk:
                dept = Table(lk.table, md, schema=lk.schema_name, autoload_with=self._engine)
        except SQLAlchemyError as exc:
            log.error("schema reflection failed: %s", type(exc).__name__)
            raise DataSourceUnavailable("Attendance database is unavailable or the mapped tables do not exist") from exc

        missing = []

        def need(table: Table, cols: Iterable[Optional[str]]):
            for c in cols:
                if c and c not in table.c:
                    missing.append(f"{table.name}.{c}")

        ec, ac = self._m.employees.columns, self._m.attendance.columns
        need(emp, [ec.employee_id, ec.name, ec.department, ec.active])
        need(att, [ac.employee_id, ac.date, ac.check_in, ac.check_out, ac.status])
        if self._m.employees.department_lookup:
            lk = self._m.employees.department_lookup
            need(emp, [lk.employee_fk_column])
            need(dept, [lk.key_column, lk.name_column])
        if missing:
            raise MappingError("Mapping refers to columns that do not exist: " + ", ".join(missing))
        self._emp, self._att, self._dept = emp, att, dept

    # ---- interface ------------------------------------------------------
    def health(self) -> SourceHealth:
        try:
            with self._engine.connect() as conn:
                conn.execute(text("SELECT 1 FROM DUAL" if self._engine.dialect.name == "oracle" else "SELECT 1"))
            self._bind()
            return SourceHealth(source=self.name, status="ok")
        except MappingError as exc:
            return SourceHealth(source=self.name, status="degraded", detail=exc.message)
        except (SQLAlchemyError, DataSourceUnavailable):
            return SourceHealth(source=self.name, status="error", detail="database unreachable")

    def list_employees(self, department: Optional[str] = None, active_only: bool = True) -> List[Employee]:
        self._bind()
        ec = self._m.employees.columns
        emp = self._emp
        cols = [emp.c[ec.employee_id].label("employee_id")]
        cols.append(emp.c[ec.name].label("name") if ec.name else text("'' AS name"))
        lk = self._m.employees.department_lookup
        stmt_from = emp
        if lk:
            d = self._dept
            stmt_from = emp.outerjoin(d, emp.c[lk.employee_fk_column] == d.c[lk.key_column])
            dept_col = d.c[lk.name_column]
            cols.append(dept_col.label("department"))
        elif ec.department:
            dept_col = emp.c[ec.department]
            cols.append(dept_col.label("department"))
        else:
            dept_col = None
            cols.append(text("NULL AS department"))
        if ec.active:
            cols.append(emp.c[ec.active].label("active"))
        else:
            cols.append(text("1 AS active"))

        stmt = select(*cols).select_from(stmt_from)
        if department is not None and dept_col is not None:
            stmt = stmt.where(dept_col == department)
        try:
            with self._engine.connect() as conn:
                rows = conn.execute(stmt).all()
        except SQLAlchemyError as exc:
            log.error("list_employees failed: %s", type(exc).__name__)
            raise DataSourceUnavailable("Attendance database query failed") from exc

        truthy = {v.lower() for v in self._m.employees.active_values}
        out = []
        for r in rows:
            is_active = str(r.active).strip().lower() in truthy
            if active_only and not is_active:
                continue
            out.append(Employee(employee_id=str(r.employee_id), name=str(r.name or ""),
                                department=(str(r.department) if r.department is not None else None),
                                active=is_active))
        return out

    def get_attendance(self, start: date, end: date, *, employee_ids: Optional[Iterable[str]] = None,
                       department: Optional[str] = None) -> List[AttendanceRecord]:
        if start > end:
            raise ValidationFailed("start date must not be after end date")
        self._bind()
        ids = None if employee_ids is None else {str(i) for i in employee_ids}
        if department is not None:
            dept_ids = {e.employee_id for e in self.list_employees(department=department, active_only=False)}
            ids = dept_ids if ids is None else ids & dept_ids
        if ids is not None and not ids:
            return []

        ac = self._m.attendance.columns
        att = self._att
        cols = [att.c[ac.employee_id].label("employee_id"), att.c[ac.date].label("day")]
        cols.append(att.c[ac.check_in].label("check_in") if ac.check_in else text("NULL AS check_in"))
        cols.append(att.c[ac.check_out].label("check_out") if ac.check_out else text("NULL AS check_out"))
        cols.append(att.c[ac.status].label("status") if ac.status else text("NULL AS status"))

        date_col = att.c[ac.date]
        if self._engine.dialect.name == "sqlite":
            in_range = (func.date(date_col) >= start.isoformat(), func.date(date_col) <= end.isoformat())
        else:  # half-open upper bound keeps DATETIME values on `end` inside the range
            in_range = (date_col >= start, date_col < end + timedelta(days=1))
        base = select(*cols).where(*in_range)

        status_map = {k.strip().lower(): v for k, v in self._m.attendance.status_map.items()}
        results: List[AttendanceRecord] = []
        chunks = [None] if ids is None else _chunks(sorted(ids), _CHUNK)
        try:
            with self._engine.connect() as conn:
                for chunk in chunks:
                    stmt = base if chunk is None else base.where(att.c[ac.employee_id].in_(chunk))
                    for r in conn.execute(stmt):
                        day = _to_date(r.day)
                        if day is None:
                            continue
                        cin, cout = _to_datetime(r.check_in, day), _to_datetime(r.check_out, day)
                        results.append(AttendanceRecord(
                            employee_id=str(r.employee_id), date=day, check_in=cin, check_out=cout,
                            status=_map_status(r.status, cin, status_map, has_status_col=bool(ac.status)),
                            raw_status=None if r.status is None else str(r.status),
                        ))
                        if len(results) > self._m.attendance.max_rows:
                            raise ValidationFailed("Result too large; narrow the date range or filters")
        except SQLAlchemyError as exc:
            log.error("get_attendance failed: %s", type(exc).__name__)
            raise DataSourceUnavailable("Attendance database query failed") from exc
        return results


def _chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _map_status(raw, check_in, status_map, *, has_status_col: bool) -> AttendanceStatus:
    if has_status_col:
        key = "" if raw is None else str(raw).strip().lower()
        target = status_map.get(key)
        if target:
            try:
                return AttendanceStatus(target)
            except ValueError:
                raise MappingError(f"status_map has invalid canonical status: {target!r}")
        try:  # source already uses canonical names
            return AttendanceStatus(key)
        except ValueError:
            return AttendanceStatus.UNKNOWN
    return AttendanceStatus.PRESENT if check_in else AttendanceStatus.ABSENT
