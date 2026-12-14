# How Pulse works

Pulse reads attendance records from the company's data, turns them into numbers (rates, late counts, anomalies,
forecast) and shows them in a website for HR teams and managers.

## 1. The big picture

```
 Browser (React website)
     |   HTTPS, JSON, "Authorization: Bearer <token>"
     v
 Vercel  -- /api/*  and /health/* --> FastAPI backend (Python)
         -- everything else       --> React site (static files)
                                            |
              +-----------------------------+------------------------------+
              v                                                            v
   Application database (Postgres)                         Attendance data source (read-only)
   users, passwords (hashed), audit log                    today: client's DUMMY data (SQL)
                                                           later: the real ERP (database or API)
```

Two databases, two jobs: the **application database** belongs to Pulse (who can log in, who looked at what).
The **attendance source** belongs to the client and Pulse can only read it.

## 2. What happens, step by step

1. **Sign in.** The user enters a username and password. The backend checks the bcrypt hash, locks the account for a
   while after repeated failures, and returns a short-lived token plus the user's role. The token is kept in memory only.
2. **Open the dashboard.** The browser asks `/api/v1/attendance/overview` for the chosen date range (and the previous
   range of the same length, to show "vs previous period").
3. **Check the user.** The backend verifies the token and the role (admin, hr, manager, employee) and works out the
   user's **scope**: HR sees everyone, a manager sees their department, an employee sees only themselves.
4. **Fetch the records.** The service asks the **connector** for employees and attendance rows for that scope and range.
   The connector is the only part that knows table names, columns or the ERP.
5. **Clean and check.** Raw status codes (`P`, `A`, `LV`...) become standard statuses. Records that look wrong are counted
   as data-quality issues instead of being silently used.
6. **Calculate.** Attendance rate, late rate, hours, per-department and per-employee figures, a daily trend, and
   anomalies (long absences, repeated lateness). Results are cached briefly.
7. **Show.** The browser draws the KPI strip, the trend chart, the status split, the department table and the
   "Needs attention" list.
8. **Forecast and Assistant.** The forecast predicts the next working days from recent weeks with an honest error
   check. The assistant answers a fixed set of question types from the same numbers. It is rule-based and offline,
   so no attendance data is sent to any AI service.
9. **Audit.** Sensitive actions (login, export, queries) are recorded with user, time and IP, never with passwords
   or request bodies.

## 3. Why swapping to the ERP is easy
Steps 5-9 never see table or column names. They only know the *canonical* shape (`Employee`, `AttendanceRecord`).
To change the data source you change step 4 only: edit `backend/mapping/sample_mapping.yaml` (a database) or add one
connector file (an API). See `docs/OCI.md`.

## 4. What each file does

### Root
| File | Purpose |
|---|---|
| `vercel.json` | Tells Vercel to run frontend + backend as one project and routes `/api` and `/health` to the backend; adds security headers |
| `docker-compose.yml` | Runs everything locally or on a VM: database, migration, backend, frontend |
| `.env.example` | Every setting with an explanation (copy to `.env`; never commit real secrets) |
| `.github/workflows/ci.yml` | Runs tests and builds on every push |
| `README.md`, `docs/*` | Overview, architecture, security, deployment (Vercel / OCI), backups, connectors |
| `tools/extract_schema.py` | Reads the client's SQL dump and lists tables/columns to help fill the mapping |
| `tools/seed_demo_sqlite.py` | Creates a **synthetic** SQLite database so you can run the UI without client data |

### Backend (`backend/`)
| File | Purpose |
|---|---|
| `main.py` | Vercel entrypoint (exposes `app`) |
| `app/main.py` | Builds the FastAPI app: security middleware, routes, error handling, startup checks |
| `app/core/config.py` | Reads settings from environment; **refuses to start** in production with unsafe values |
| `app/core/security.py` | Password hashing and token creation/verification |
| `app/core/middleware.py` | Security headers, request ids, rate limiting, real-client-IP handling |
| `app/core/errors.py` | Clean JSON errors; no stack traces leak to users |
| `app/core/logging_config.py` | JSON logs without personal data |
| `app/core/cache.py` | Small time-based cache for calculated results |
| `app/db/models.py`, `session.py` | Application database tables (users, audit log) and connection setup |
| `alembic/` | Database migrations (create/upgrade the application tables) |
| `app/domain/models.py` | The canonical data shapes everything else relies on |
| `app/connectors/base.py` | The interface any data source must implement (3 methods) |
| `app/connectors/sample_sql.py` | Reads the client's sample/real **SQL database**, read-only, using the mapping file |
| `app/connectors/mapping.py` | Loads and validates `sample_mapping.yaml` (table, columns, status codes, schema) |
| `app/connectors/registry.py` | Picks the data source from configuration |
| `app/connectors/in_memory.py` | Fake source for tests/demos |
| `app/connectors/live_stub.py` | Empty placeholder for the future ERP API connector |
| `mapping/sample_mapping.yaml` | **The one file to edit** when the source tables change |
| `app/validation/quality.py` | Data-quality checks on incoming records |
| `app/analytics/metrics.py` | The maths: rates, hours, groupings, anomalies |
| `app/analytics/forecast.py` | Forecast + unusual-day detection + accuracy backtest |
| `app/analytics/service.py` | Ties source + validation + maths together and enforces limits (e.g. max 366 days) |
| `app/ai/assistant.py` | Understands the supported questions and composes answers |
| `app/ai/providers.py` | Reserved hook for an optional LLM (not used by default) |
| `app/api/routes_auth.py` | Login, current user, change password, user management |
| `app/api/routes_data.py` | Overview, employees, quality, CSV export, forecast, assistant |
| `app/api/routes_health.py` | `/health/live`, `/health/ready`, optional `/metrics` |
| `app/api/deps.py` | "Who is this user and what may they see?" |
| `app/api/audit.py` | Writes audit records |
| `app/cli.py` | `create-admin` and `check-config` commands |
| `tests/` | 104 automated tests (security, permissions, maths, connectors, migrations, deployment) |
| `requirements*.txt`, `Dockerfile` | Dependencies and container build (`requirements-oracle.txt` adds the Oracle driver) |

### Frontend (`frontend/`)
| File | Purpose |
|---|---|
| `index.html`, `src/main.tsx` | Page shell; loads the (self-hosted) font and mounts the app |
| `src/App.tsx` | Layout: sidebar, top bar, date-range control, page switching, sign-out |
| `src/api.ts` | The only code that talks to the backend; handles the token and 401s |
| `src/pages/Login.tsx` | Sign-in screen |
| `src/pages/Overview.tsx` | KPI strip, trend, status split, departments, needs-attention |
| `src/pages/Employees.tsx` | Paged employee table |
| `src/pages/Forecast.tsx` | Forecast chart, table, reliability note |
| `src/pages/Assistant.tsx` | Question box with suggested questions |
| `src/components/Charts.tsx` | Trend, status and forecast charts (plain SVG, no chart library) |
| `src/components/ui.tsx`, `icons.tsx` | Shared building blocks and icons |
| `src/lib/format.ts` | Dates, percentages, number formatting |
| `src/styles.css` | The whole visual design (colours, spacing, responsive layout) |
| `nginx.conf`, `Dockerfile` | Only used for Docker/OCI deployments; Vercel ignores them |

## 5. Who can do what
| Role | Sees | Export CSV | Forecast |
|---|---|---|---|
| admin / hr | everyone | yes | yes |
| manager | own department | yes | yes |
| employee | only themselves | no | no |
