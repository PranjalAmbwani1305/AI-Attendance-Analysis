# Architecture

## Layers and the one rule
Dependencies point **downwards only**. Analytics, AI, reports and API import canonical models
(`app/domain`) and the `AttendanceDataSource` interface - never a connector, SQL, or a client column name.

| Layer | Package | Knows about |
|---|---|---|
| API | `app/api` | HTTP, auth, scope, `AttendanceService` |
| Services | `app/analytics/service.py`, `app/ai` | canonical models, data-source interface |
| Pure logic | `app/analytics/metrics.py`, `app/validation` | canonical models only |
| Connectors | `app/connectors` | the ONLY layer aware of a source's schema/API |
| App DB | `app/db` | users + audit log (Alembic-managed) |

## Business rules (confirm with the client)
- PRESENT + check-in after `LATE_AFTER` (default 09:30, boundary is not late) -> LATE
- PRESENT with known worked time below `HALF_DAY_HOURS` (default 4h) -> HALF_DAY
- attendance_rate = (present + late + 0.5 x half_day) / (present + late + half_day + absent)
- Approved leave, holidays and weekly offs are excluded from the rate denominator
- Anomalies: 3+ consecutive working-day absences (weekly offs/holidays don't break a streak, leave does);
  5+ late arrivals in the period

## Data scoping
`api/deps.py::scope_for` derives the visible data from the user's role **server-side**: managers are pinned to
their department (requesting another returns 403), employees to their own id. The client cannot widen scope.
Cache keys include the scope, so one user's cached result is never served to another scope.

## Two databases
1. **Client attendance DB** - read-only, never migrated, never written.
2. **Application DB** (PostgreSQL in production) - users, audit log; schema owned by Alembic.
