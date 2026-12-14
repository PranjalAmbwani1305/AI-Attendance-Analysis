# Deployment, migrations and rollback

## First deployment
```bash
cp .env.example .env     # fill in SECRET_KEY, POSTGRES_PASSWORD, ALLOWED_HOSTS, CORS_ORIGINS
docker compose up -d --build            # db -> migrate (once) -> backend -> frontend
docker compose run --rm backend python -m app.cli create-admin --username admin
docker compose run --rm backend python -m app.cli check-config
curl -fsS http://localhost:8080/health/ready
```
Put TLS-terminating infrastructure in front of port 8080. `/health/live` = process up (liveness probe);
`/health/ready` = app DB reachable and data source ok-or-not-configured (readiness probe, 503 otherwise).

## Mapping the client's database
Mount your edited `mapping/sample_mapping.yaml` (it contains names, not data) and set `SAMPLE_DB_URL` to a
**read-only** account. Check `/health/ready` -> `data_source: ok`; if `degraded`, read the mapping error.

## Migration strategy (application DB only)
- Production never auto-creates tables; Alembic is the only schema path (`alembic upgrade head`, run by the `migrate` service).
- Every migration needs a working `downgrade()`; CI-style test `test_migrations` checks upgrade, downgrade, and model/migration drift.
- Prefer **expand/contract**: add nullable columns -> deploy code that writes both -> backfill -> later drop the old column.
- Take a backup before every migration (BACKUP_RECOVERY.md).
- The client's attendance DB is never migrated.

## Rollback
| Situation | Action |
|---|---|
| Bad code, schema unchanged | `git checkout <previous tag>` -> `docker compose up -d --build backend frontend` |
| Bad code + migration applied | stop backend -> `docker compose run --rm migrate alembic downgrade -1` -> deploy previous version. If the downgrade would lose data, restore the pre-migration backup instead |
| Bad mapping/config | revert the file / env var and `docker compose up -d backend` (no data is affected; the client DB is read-only) |
| Suspected compromise | rotate `SECRET_KEY` (invalidates all tokens), deactivate users, review `audit_logs` |
Tag every release (`git tag v1.x`) so "previous version" is unambiguous.

## Performance notes
Stateless API (scale horizontally; see SECURITY limitations on rate limit/cache). 60-s result cache; range capped at 366 days;
employees list paginated (max 500); ID filters chunked at 1000; result cap 500k rows. Ask the client's DBA for an index on
`(employee column, date column)` of the attendance table - the connector filters on exactly those. Tested: 18,000 records
(200 employees x 90 days) analysed in well under 2 s.
