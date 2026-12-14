# Pulse - AI Attendance Intelligence

Attendance analytics, reporting, data-quality validation and an AI assistant for HR teams and managers.
**Source-independent:** analytics, AI and the dashboard never know whether data comes from the client's
sample SQL database or a future live system.

```
React/TS dashboard -> FastAPI -> AttendanceService (analytics, validation, reports, assistant)
                                        | depends only on
                                 AttendanceDataSource  (interface)
                          +-------------+--------------+
                   SampleSqlConnector            LiveSystemConnector
                   (built, mapping-driven)       (stub - awaiting client authorisation)
```

## Quick start (development)

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

# 1. Run the schema extractor on the client's .sql file LOCALLY (it never reads row data)
python ../tools/extract_schema.py path/to/sample.sql -o schema_report.md
# 2. Edit mapping/sample_mapping.yaml to match the real table/column names
# 3. Point at a READ-ONLY copy of the sample DB (never commit credentials)
export SAMPLE_DB_URL='mysql+pymysql://readonly_user:***@host:3306/dbname'

python -m app.cli create-admin --username admin     # prompts for a password
uvicorn app.main:app_factory --factory --reload     # http://localhost:8000/docs (dev only)

cd ../frontend && npm install && npm run dev        # http://localhost:5173
```

Tests: `cd backend && python -m pytest -q` (97 backend tests, synthetic data only; `tools/` has 8 more).

## Privacy rules (non-negotiable)
Client SQL/data is never committed (`.gitignore` blocks `*.sql`, `*.db`), never put in tests, logs, or LLM
prompts. The shipped assistant is offline and rule-based. Schema is discovered locally; nothing is invented.

## Production-readiness map

| Requirement | Where |
|---|---|
| Secure configuration / env vars | `core/config.py` (production refuses weak secret, wildcard CORS/hosts, SQLite), `.env.example` |
| AuthN + RBAC | `core/security.py`, `api/deps.py`; roles admin / hr / manager (own dept) / employee (self) |
| Secure DB connectivity | read-only sessions, bound parameters, validated identifiers (`connectors/`) |
| Input validation | pydantic models, query bounds, date-range cap, identifier validation |
| Error handling | `AppError` hierarchy, uniform JSON errors, no internals leaked |
| Logging / monitoring | JSON logs with request id, audit table, Prometheus `/metrics` (token-gated) |
| API security | rate limits, lockout, body cap, headers, CORS allow-list, trusted hosts, CSV-injection guard |
| Testing | `backend/tests` - unit, contract, API, security, migration |
| How it works | `docs/HOW_IT_WORKS.md` |
| Deployment | `vercel.json` + `docs/VERCEL.md` (demo on Vercel), `docs/OCI.md` (client's OCI / ERP), or `Dockerfile`s / `docker-compose.yml`; `.github/workflows/ci.yml` |
| Migrations | Alembic (`backend/alembic`) - app DB only; client DB is never modified |
| Backup / recovery | `docs/BACKUP_RECOVERY.md` |
| Performance | TTL cache, pagination, range cap, chunked queries, stateless service |
| Health checks | `/health/live`, `/health/ready` |
| Docs / rollback | `docs/` (ARCHITECTURE, CONNECTORS, SECURITY, DEPLOYMENT incl. rollback) |

See `docs/` for details and the **known limitations** in `docs/SECURITY.md`.
