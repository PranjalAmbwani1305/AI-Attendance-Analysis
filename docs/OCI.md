# Moving Pulse from the Vercel demo to the client's OCI / ERP

The app is built so that **only the connector and the environment change** between the demo and production.
Analytics, AI, API and the dashboard never know where the data comes from (see ARCHITECTURE.md).

| | Vercel demo (now) | Client OCI (production) |
|---|---|---|
| Runs as | Vercel services (`vercel.json`) | Docker containers (`backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`) |
| Attendance data | client's **dummy** SQL data via `SAMPLE_DB_URL` | their **ERP** (read-only DB account, or a REST connector) |
| App DB (users, audit) | Neon Postgres | OCI Database with PostgreSQL (or any Postgres) |
| `TRUST_FORWARDED_FOR` | `true` | **`false`** - uvicorn already reads the proxy headers (`--proxy-headers`) |
| Secrets | Vercel env vars | OCI Vault / instance env vars |
| Migrations | run from your laptop | `docker compose run --rm migrate` |

Nothing Vercel-specific is needed on OCI: you can delete `vercel.json` and `backend/main.py` from the client's copy
(or leave them, they are inert).

## A. Deploy on one OCI Compute VM (simplest, uses the existing compose file)
1. Create a VM (Oracle Linux/Ubuntu), install Docker + the compose plugin. Put it in a **private subnet** if the
   ERP DB is private; expose only the load balancer.
2. `cp .env.example .env` and fill: `SECRET_KEY`, `POSTGRES_PASSWORD`, `ALLOWED_HOSTS`, `CORS_ORIGINS`,
   `SAMPLE_DB_URL`, `TRUST_FORWARDED_FOR=false`. (Compose ships its own Postgres; for production prefer OCI's managed
   PostgreSQL and set `APP_DATABASE_URL` accordingly, removing the `db` service.)
3. `docker compose up -d --build`, then `docker compose run --rm backend python -m app.cli create-admin --username admin`.
4. Put an **OCI Load Balancer** (TLS certificate, HTTP->HTTPS) in front of port 8080. Health check: `/health/live`.
5. Open the NSG/security list so the VM can reach the ERP database port (Oracle default 1521) and nothing else inbound
   except from the load balancer.

Alternatives with the same images: **OCI Container Instances** (no VM to patch) or **OKE** (Kubernetes). Push images to
**OCIR**. If you run several replicas, move the rate-limit/cache to Redis first (SECURITY.md, known limitations).

## B. Connecting the ERP
### B1. ERP database is Oracle (most common on OCI) - already supported
```bash
docker build --build-arg REQUIREMENTS=requirements-oracle.txt -t pulse-backend ./backend   # adds the oracledb driver
SAMPLE_DB_URL='oracle+oracledb://PULSE_RO:***@db-host:1521/?service_name=ERPSERVICE'
```
1. Ask the client's DBA for a dedicated account that has **only** `CREATE SESSION` + `SELECT` on the 2-3 tables needed:
   `GRANT SELECT ON hr.attendance_table TO pulse_ro;` (this grant, not our code, is the real read-only guarantee; the app
   also issues `SET TRANSACTION READ ONLY`).
2. Run `python tools/extract_schema.py <schema export>.sql` (or ask the DBA for table/column lists) and edit
   `backend/mapping/sample_mapping.yaml`. ERP tables are usually owned by another schema - use the new `schema:` key:
   ```yaml
   employees:  { table: EMP_MASTER, schema: HR, columns: {...} }
   attendance: { table: ATT_PUNCHES, schema: HR, columns: {...} }
   ```
3. Check `/health/ready` -> `data_source: ok` (if `degraded`, the message names the missing column).
4. For Autonomous Database (TLS/wallet) follow Oracle's python-oracledb connection docs; the URL above works with a
   TLS connect string, wallet-based connections need extra `connect_args`.

> **Not tested against a real Oracle server** (none available here). Expect to spend a short session debugging
> column types/date formats on the first real connection. Everything else is covered by the existing test-suite.

### B2. ERP exposes only a REST API (no DB access) - needs a new connector
Implement the 3 methods of `AttendanceDataSource` in `app/connectors/` (see CONNECTORS.md checklist), register it in
`registry.py`, run `tests/test_connector_contract.py` against it. No other layer changes. Do this only after you have the
API documentation, the auth method and a read-only credential - I did not invent field names.

### B3. Other databases (MySQL, PostgreSQL, SQL Server)
MySQL/PostgreSQL already work. SQL Server needs `pyodbc` + the ODBC driver in the image and a read-only branch in
`make_readonly_engine` (DB-level `SELECT`-only account is sufficient meanwhile).

## C. Questions to ask the client now (so nothing blocks the handover)
1. ERP name/version and where attendance lives: **database** (which engine/version) or **API only**?
2. Who deploys (their team or you), and which OCI service do they prefer (VM / Container Instances / OKE)?
3. Network: is the ERP DB reachable from the app's subnet? Which port, any allow-list, VPN?
4. Who creates the read-only account and the managed PostgreSQL for the app DB?
5. **Login:** Pulse currently has its own username/password users (admin/hr/manager/employee). Do they need single
   sign-on with OCI IAM / the ERP's identity provider? (Not built; tell me early, it is a separate piece of work.)
6. Data rules to confirm: late-after time, half-day hours, holiday/leave codes (ARCHITECTURE.md, "Business rules").
7. Retention/audit/compliance requirements for HR data, and who owns backups (BACKUP_RECOVERY.md).

## D. Cut-over checklist
- [ ] Image built with `requirements-oracle.txt` if Oracle
- [ ] `APP_ENV=production`, strong `SECRET_KEY`, real `ALLOWED_HOSTS`/`CORS_ORIGINS`, `TRUST_FORWARDED_FOR=false`
- [ ] Mapping file edited and `/health/ready` shows `data_source: ok`
- [ ] Migrations applied, admin created, TLS on the load balancer
- [ ] Numbers spot-checked against a report from the ERP for one department and one week
- [ ] Tag the release (`git tag v1.0`) so rollback is unambiguous (DEPLOYMENT.md)
