# System Design - Pulse (AI Attendance Intelligence)

Legend: **[BUILT]** implemented and covered by tests - **[PLANNED]** designed, not implemented - **[BLOCKED]** needs input from the client.

## 1. Requirement analysis

### Users and goals
| User | Needs |
|---|---|
| HR / admin | Org-wide attendance rate, late/absence trends, data-quality problems, exports, user management |
| Manager | Same, limited to own department; early warning about patterns |
| Employee | Own attendance only |
| Client IT / DBA | Read-only integration, no writes, auditable access |

### Functional requirements
| ID | Requirement | Status |
|---|---|---|
| F1 | Read attendance from the client's sample SQL DB through a mapping, without hard-coding its schema | BUILT |
| F2 | Pluggable connector so a live system can replace the sample DB without touching analytics/AI/UI | BUILT (interface + contract tests); live connector BLOCKED |
| F3 | Metrics: rates, late/half-day/absent/leave, per employee/department/day | BUILT |
| F4 | Data-quality validation (duplicates, impossible times, unmapped statuses...) | BUILT |
| F5 | Anomaly detection (absence streaks, frequent lateness) | BUILT |
| F6 | Forecast next working days' attendance rate with uncertainty + backtest | BUILT |
| F7 | Natural-language questions answered from computed numbers | BUILT (rule-based, offline) |
| F8 | CSV report export (injection-safe, audited) | BUILT |
| F9 | AuthN, RBAC (admin/hr/manager/employee), user management, audit log | BUILT |
| F10 | In-app alerts from anomalies/forecasts (no WhatsApp - removed by decision) | PLANNED |
| F11 | HR-policy Q&A with citations (RAG) | PLANNED - needs client policy documents |
| F12 | Scheduled reports | PLANNED |

### Non-functional requirements
| Area | Target | Evidence / status |
|---|---|---|
| Security | OWASP ASVS-style controls: authn, authz, injection, config, logging | BUILT, see SECURITY.md; not independently pen-tested |
| Privacy | Client data never in repo, tests, logs, or LLM prompts | BUILT (enforced by design + `.gitignore`; schema extractor never reads rows) |
| Performance | Dashboard overview < 2 s for 200 employees x 90 days | Tested in-process (test_performance); real-DB latency unmeasured |
| Availability | Stateless API, liveness/readiness probes, graceful shutdown | BUILT; HA topology PLANNED |
| Maintainability | Layered, interface-driven, 90+ tests, typed models | BUILT |
| Observability | Structured logs, request ids, Prometheus metrics, audit table | BUILT; dashboards/alert rules PLANNED |
| Recoverability | Backup/restore + migration rollback procedures | Documented; restore **not rehearsed** here |
| Compliance | Data-protection obligations (e.g. India's DPDP Act 2023) | Not assessed - needs legal review with the client |

## 2. Architecture

```mermaid
flowchart LR
  U[Browser<br/>React + TS] -->|HTTPS| LB[TLS reverse proxy / LB]
  LB --> N[nginx<br/>static + /api proxy]
  N --> API[FastAPI API]
  subgraph API_internals[API process]
    MW[Middleware: request-id, limits, headers, metrics]
    AUTH[Auth + RBAC + data scope]
    SVC[AttendanceService<br/>analytics - validation - forecast - assistant]
    MW --> AUTH --> SVC
  end
  API --- API_internals
  SVC -->|AttendanceDataSource interface| CONN{Connector registry}
  CONN --> S[SampleSqlConnector<br/>read-only, mapping-driven]
  CONN -.-> L[LiveSystemConnector<br/>stub, BLOCKED]
  S -->|read-only| CDB[(Client sample MySQL)]
  L -.->|authorised API/DB later| LIVE[(Client live system)]
  API --> PG[(PostgreSQL<br/>users, audit_logs)]
  API --> M[/metrics - token gated/]
```

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant D as App DB
  participant S as AttendanceService
  participant C as Connector
  B->>A: GET /attendance/overview (Bearer JWT)
  A->>A: rate limit, size cap, request-id
  A->>D: load user (role, active)  
  A->>A: derive Scope from role (server-side)
  A->>S: overview(range, scope)
  S->>S: cache hit? (key includes scope)
  S->>C: list_employees / get_attendance (read-only, bound params)
  C-->>S: canonical records
  S->>S: validate -> summarise -> trend -> anomalies
  S-->>A: result
  A-->>B: JSON (+ security headers)
```

### Key decisions (and why)
| Decision | Rationale | Trade-off |
|---|---|---|
| Connector interface + canonical models | Live system is unknown/unauthorised; isolates all client-schema knowledge in one layer | One mapping layer to maintain |
| Mapping in YAML, validated against reflected schema | No invented schema; typo cannot become SQL injection | Single-table mapping per entity (joins beyond department lookup need a code change) |
| Query the client DB live (no copy) | No client data stored by us; simplest privacy story | Load on client DB at scale -> see Scalability |
| Rule-based assistant, no Text-to-SQL | Cannot hallucinate numbers or run arbitrary SQL; zero LLM cost/privacy exposure | Limited question coverage |
| Statistical forecast, not deep learning | Explainable, tiny data, backtested vs. baseline | Weak on shocks (holidays, events) |
| PostgreSQL for app DB, Alembic migrations | Standard, transactional, easy backups | Extra service vs SQLite |
| JWT access tokens (30 min), DB-checked role | Stateless scaling + immediate deactivation | No refresh/revocation list yet |

## 3. Database schema

### Application DB [BUILT] (Alembic `0001`)
```mermaid
erDiagram
  users ||--o{ audit_logs : "acts in"
  users {
    int id PK
    string username UK
    string password_hash "bcrypt"
    string role "admin|hr|manager|employee"
    string department "manager scope"
    string employee_id "employee scope"
    bool is_active
    int failed_attempts
    datetime locked_until
    datetime created_at
  }
  audit_logs {
    int id PK
    datetime ts "indexed"
    int user_id FK
    string event "indexed"
    text detail
    string ip
    string request_id
  }
```
Planned additions [PLANNED]: `alerts(id, type, scope, payload, created_at, acknowledged_by)`, `report_schedules`, `policy_documents/chunks` (RAG), `llm_usage` (cost metering), refresh-token table.

### Client attendance DB [BLOCKED on real schema]
Never migrated or written. Our *logical* canonical model: `Employee(employee_id, name, department, active)` and
`AttendanceRecord(employee_id, date, status, check_in, check_out, raw_status)`. Run `tools/extract_schema.py`
locally and bring back only the schema report so the mapping can be finalised.

## 4. API design (all JSON, prefix `/api/v1`, errors as `{error:{code,message,request_id}}`)
| Method & path | Roles | Purpose |
|---|---|---|
| POST `/auth/login` | public (rate-limited) | token |
| GET `/auth/me`, POST `/auth/change-password` | any | profile / password |
| POST, GET `/users`, PATCH `/users/{id}` | admin | user management |
| GET `/attendance/overview?start&end&department` | all (scoped) | KPIs, trend, departments, anomalies |
| GET `/attendance/employees?...&limit&offset` | all (scoped) | paginated per-employee stats |
| GET `/attendance/quality` | admin, hr | data-quality issues |
| GET `/reports/employees.csv` | admin, hr, manager | audited export |
| GET `/analytics/forecast?horizon&history_days` | admin, hr, manager | forecast + backtest + unusual days |
| POST `/assistant/query`, GET `/assistant/examples` | all (scoped) | Q&A over computed numbers |
| GET `/health/live`, `/health/ready`, `/metrics` | ops | probes / Prometheus (token) |

Versioning via `/v1`; additive changes only within a version. Status codes: 401 auth, 403 role/scope, 422 validation, 423 locked, 429 rate limit, 503 data source unavailable.

## 5. Technology selection
FastAPI (typed, async-capable, OpenAPI) - SQLAlchemy 2 Core/ORM (read-only reflection for the client DB) - Alembic - PostgreSQL 16 - PyJWT + bcrypt -
prometheus_client - React 18 + TypeScript (strict) + Vite - nginx (unprivileged) - Docker/Compose - GitHub Actions (tests, `pip-audit`, frontend build).
Intentionally **not** used yet: Redis, Celery, vector DB, LLM SDKs - each is added only when its feature is built.

## 6. Scalability plan
| Stage | Trigger | Change |
|---|---|---|
| 0 (now) | pilot, < ~500 employees | single API container, live read-only queries, 60 s in-process cache |
| 1 | > 1 API replica | Redis for rate-limit + cache (current ones are per-process) |
| 2 | slow/loaded client DB (> ~1M attendance rows or DBA complaints) | scheduled ingestion into our own **daily-aggregate table** (employee x day) so dashboards stop hitting the client DB; needs client approval for data retention |
| 3 | many tenants/clients | tenant id on every table, per-tenant connector config + secrets manager, row-level security |
| 4 | heavy analytics | read replica / columnar store; background workers for reports and forecasts |
Client-DB protection already in place: date-range cap (366 d), 500k row cap, ID-chunked queries, read-only sessions.

## 7. AI/ML plan and honest assessment
| Capability | Where it helps | Status |
|---|---|---|
| Forecasting + unusual-day detection | planning staffing; spotting events | BUILT (aggregates only; ships a backtest so users can see it is only modestly better than "same as last week" on noise-only data) |
| NLP Q&A | self-serve answers | BUILT rule-based; LLM rephrasing PLANNED, optional |
| RAG over HR policies | "how many casual leaves?" with citations | PLANNED, needs documents; embeddings + vector store |
| Agents / automation | alert triage, scheduled summaries | PLANNED, as *workflow automation*; an autonomous agent with write access is not justified |
| Individual-level prediction ("who will be absent") | - | **Deliberately not built**: high fairness/legal risk, easy misuse for HR decisions, low data quality |

### Risk register (AI, privacy, operations)
| Risk | Mitigation (built unless noted) |
|---|---|
| Hallucinated figures | assistant composes answers from computed numbers only; no free-form SQL. For future LLM: constrain to aggregated JSON, require citations, add an evaluation set, refuse when evidence is missing [PLANNED] |
| Prompt injection (future RAG/LLM) | treat documents as untrusted; no tool execution from model output; no write tools [PLANNED] |
| Privacy leakage to LLM vendors | none today. Rule: only aggregated, de-identified data may leave the process; pseudonymise employee ids; data-processing agreement before any vendor use [PLANNED] |
| Misuse of forecasts for discipline | forecasts are department/org-level only; UI shows uncertainty + backtest; restrict to hr/manager |
| Model drift / seasonality shocks | backtest on every request; warning when baseline wins; holiday calendar input [PLANNED] |
| Biased or wrong data from live system | validation module surfaces quality problems instead of hiding them |
| LLM cost runaway (future) | per-user quota, caching, `llm_usage` metering, budget alerts [PLANNED] |
| Operational | single-process limits (documented), backup/restore runbook, rollback table, health probes |

## 8. Cost drivers (no prices claimed - verify with current vendor pricing)
Compute for 1-2 small API containers + a small managed PostgreSQL + object storage for encrypted backups; egress; log/metric storage.
Today there are **no per-request LLM or embedding costs**. If an LLM is added: cost ~ requests x (prompt + completion tokens) x unit price; aggregate-only prompts
keep tokens small, and caching repeated questions reduces it further. Embedding/vector storage cost for RAG scales with policy document volume (small).

## 9. Testing strategy
Unit (analytics, forecast, validation) - **contract tests every connector must pass** - API/RBAC matrix - security (injection, token tampering, headers, rate limit,
CSV injection, error leakage) - migration up/down + model drift - performance smoke - real-server end-to-end run (done manually; see README) - CI runs all.
Not yet covered: real MySQL behaviour (tests use SQLite), load testing, browser E2E tests, Docker build.
